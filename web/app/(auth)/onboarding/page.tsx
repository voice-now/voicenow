'use client';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { Fragment, Suspense, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { getSupabase } from '@/lib/supabase';
import StepWhatsapp from '@/components/onboarding/step-whatsapp';
import StepBusiness from '@/components/onboarding/step-business';
import StepAgentConfig from '@/components/onboarding/step-agent-config';
import StepKnowledge from '@/components/onboarding/step-knowledge';
import StepPersona from '@/components/onboarding/step-persona';
import StepTrialCall from '@/components/onboarding/step-trial-call';
import StepPublish from '@/components/onboarding/step-publish';
import { Button } from '@/components/ui/button';
import { Logo } from '@/components/brand/logo';
import { Check } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';
import { clearReturnedInvoice, invoiceReturnPath, returnedInvoice } from '@/lib/checkout';
import PaymentReturn from '@/components/onboarding/payment-return';

// Wizard 6 langkah (restrukturisasi 20 Sep , laporan uji user):
// 1 Profil bisnis · 2 Basis pengetahuan · 3 Persona & suara · 4 Uji panggilan ·
// 5 Terbitkan & sambungkan WhatsApp · 6 Hubungkan WhatsApp (Meta Embedded Signup).
// TRL-03 (2026-09-23): langkah 5 TIDAK lagi memilih paket / checkout , trial otomatis,
// paket dipilih di /billing dari pemakaian nyata (docs/14 §1 baris 3b).
// Perubahan vs reorder 18 Sep: (a) langkah "template alur panggilan" DIHAPUS ,
// template mengikuti jenis bisnis di langkah 1 (dua grid kartu berisi pilihan
// hampir sama terasa duplikasi bagi user); (b) pemilihan persona/suara DIPISAH
// dari halaman uji panggilan. Penautan kanal tetap langkah terakhir (Meta Embedded
// Signup; tidak ada QR dan tidak ada provisioning container).
// baru terjadi di langkah terbit (lihat docs/16 §Catatan deviasi).
// CATATAN MIGRASI: onboarding_step 1..6 di tenants.agent_config ikut urutan
// ini. Draft lama di langkah 3-4 lama akan resume di persona/uji panggilan ,
// hanya geser satu langkah, tanpa migrasi data. Langkah 6 TIDAK lewat
// advanceTo(): StepPublish sudah menulis onboarding_step:6 sebelum RPC publish
// , menulis agent_config lagi SETELAH publish membuat status draft≠published.
// 1 Nov 2026: UI menjadi 7 langkah , "Konfigurasi agen" (register sapaan,
// bahasa, nomor admin) keluar dari langkah 1 menjadi langkah 2 sendiri.
// STORED onboarding_step 1..6 TIDAK berubah (RPC publish terikat step 6):
// UI 1 Profil bisnis · UI 2 Konfigurasi agen (masih stored 1) · UI 3 Basis
// pengetahuan (stored 2) · UI 4 Persona (3) · UI 5 Uji panggilan (4) ·
// UI 6 Terbitkan (5) · UI 7 WhatsApp (6).

// UI step (1..7) → nilai stored onboarding_step (1..6).
const UI_TO_STORED = [1, 1, 2, 3, 4, 5, 6];
// stored onboarding_step (1..6) → UI step untuk resume draft lama.
const STORED_TO_UI = [1, 3, 4, 5, 6, 7];

function clampStep(s: number): number {
  if (!Number.isFinite(s) || s < 1) return 1;
  if (s > 6) return 6;
  return Math.floor(s);
}

function clampUi(s: number): number {
  if (!Number.isFinite(s) || s < 1) return 1;
  if (s > 7) return 7;
  return Math.floor(s);
}

function OnboardingInner() {
  const router = useRouter();
  const { t } = useT();
  const to = t.auth.onboarding;
  const [step, setStep] = useState<number | null>(null);
  const [tenant, setTenant] = useState<any | null>(null);
  const [checking, setChecking] = useState(true);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutErr, setLogoutErr] = useState('');
  const logoutFlight = useRef(false);
  const [paymentReturn, setPaymentReturn] = useState<{ invoiceId: string; userId: string } | null>(null);
  const [paymentDismissed, setPaymentDismissed] = useState(false);

  async function handleLogout() {
    if (logoutFlight.current) return;
    logoutFlight.current = true;
    setLoggingOut(true);
    setLogoutErr('');
    try {
      const { error } = await getSupabase().auth.signOut({ scope: 'local' });
      if (error) throw error;
      // Saved tenant drafts stay in the account; signing out never deletes them.
      router.replace(invoiceReturnPath('/login'));
    } catch {
      setLogoutErr(t.onboarding.nav.logoutFailed);
    } finally {
      logoutFlight.current = false;
      setLoggingOut(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const supabase = getSupabase();
      const { data: { session } } = await supabase.auth.getSession();
      if (cancelled) return;
      if (!session) {
        router.replace(invoiceReturnPath('/login'));
        return;
      }
      const invoiceId = returnedInvoice();
      if (invoiceId && !paymentDismissed) {
        setPaymentReturn({ invoiceId, userId: session.user.id });
        setChecking(false);
        return;
      }
      // Resume TANPA memandang status (bug 20 Sep: query dulu hanya
      // status='draft' sehingga tenant yang baru terbit membuat reload wizard
      // jatuh ke langkah 1 dan langkah 6 (penautan WhatsApp) tak terjangkau).
      const { data: rows, error } = await supabase
        .from('tenants')
        .select('*')
        .order('updated_at', { ascending: false })
        .limit(1);
      if (cancelled) return;
      const row = !error && rows && rows.length > 0 ? rows[0] : null;
      if (!row) {
        setStep(1);
      } else if (String(row.status || 'draft') === 'draft') {
        setTenant(row);
        // Masih draft = belum terbit/provision (StepPublish menulis step 6 SEBELUM bayar/publish):
        // kembali dari halaman DOKU atau penerbitan gagal → ulangi dari langkah Terbitkan, bukan penautan.
        const savedStored = Math.min(clampStep(Number(row.agent_config?.onboarding_step) || 1), 5);
        const savedVertical = String(row.vertical || row.agent_config?.vertical || '');
        const hasType = ['villa', 'restaurant', 'clinic', 'retail', 'properti', 'logistik', 'sales_meeting'].includes(savedVertical);
        // Draft lama tersimpan di stored>3 tanpa persona → personalia (UI 4).
        const resumeUi = !hasType ? 1 : savedStored > 3 && !row.agent_config?.persona_id ? 4 : STORED_TO_UI[savedStored - 1];
        setStep(clampUi(resumeUi));
      } else if (['awaiting_qr', 'provisioning'].includes(String(row.status))) {
        // Sudah terbit → satu langkah yang tersisa = penautan kanal WhatsApp.
        setTenant(row);
        setStep(7);
      } else {
        // active/suspended/expired = onboarding tuntas → dashboard.
        router.replace('/dashboard');
        return;
      }
      setChecking(false);
    })();
    return () => { cancelled = true; };
  }, [router, paymentDismissed]);

  async function advanceTo(nextUiStep: number) {
    const target = clampUi(nextUiStep);
    const stored = UI_TO_STORED[target - 1];
    if (!tenant) {
      setStep(target);
      return;
    }
    try {
      const supabase = getSupabase();
      const { data: fresh } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
      if (!fresh) {
        setStep(target);
        return;
      }
      const merged = { ...(fresh.agent_config || {}), onboarding_step: stored };
      const { data: updated } = await supabase
        .from('tenants')
        .update({ agent_config: merged, updated_at: new Date().toISOString() })
        .eq('id', tenant.id)
        .select('*')
        .single();
      if (updated) setTenant(updated);
      else setTenant({ ...fresh, agent_config: merged });
    } catch {
      // keep local step even if update fails
    }
    setStep(target);
  }

  function handleBusinessSaved(newTenant: any) {
    setTenant(newTenant);
  }

  if (paymentReturn) {
    return <PaymentReturn {...paymentReturn} onContinue={() => {
      clearReturnedInvoice();
      setPaymentReturn(null);
      setChecking(true);
      setPaymentDismissed(true);
    }} onLogout={() => void handleLogout()} loggingOut={loggingOut} logoutError={logoutErr} />;
  }

  if (checking || step === null) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center gap-3 p-6 sm:p-8">
          <div className="h-6 w-6 animate-spin motion-reduce:animate-none rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={to.loadingAria} />
          <p className="text-sm text-muted-foreground">{t.common.state.loading}</p>
        </CardContent>
      </Card>
    );
  }

  const totalSteps = 7;

  return (
    <Card>
      {/* Padding horizontal dikendalikan tiap step (px-6 sm:px-8) ,
          CardContent nol supaya nav border-t memenuhi lebar kartu. */}
      <CardHeader className="space-y-0 px-6 pb-4 pt-6 sm:px-8 sm:pb-5 sm:pt-7">
        {/* RUX-V8: kepala wizard dibuat ringkas , judul & subjudul dihapus karena
            informasi progres dipindah ke stepper berlabel (nomor + nama langkah).
            OPS-05 (21 Nov 2026): progres kini juga tampil sebagai ringkasan yang
            terbaca di semua lebar (langkah n dari 7 · langkah aktif · langkah
            berikutnya) supaya pengguna tidak menebak posisinya di ponsel. */}
        <div className="flex items-center justify-between gap-3">
          <Logo className="h-7 w-auto object-contain" />
          <Button type="button" variant="ghost" data-testid="onboarding-logout" onClick={() => void handleLogout()} disabled={loggingOut} className="ml-auto min-h-[44px] shrink-0 px-3">
            {loggingOut ? t.onboarding.nav.loggingOut : t.onboarding.nav.logout}
          </Button>

        </div>

        {logoutErr && <p role="alert" data-testid="onboarding-logout-error" className="text-sm text-destructive">{logoutErr}</p>}

        <h1 className="sr-only" aria-live="polite">
          {to.steps[step]} , {to.progressLabel.replace('{n}', String(step))}
        </h1>

        {/* Ringkasan journey: penghitung, langkah aktif, dan langkah berikutnya.
            Sengaja aria-hidden — pembaca layar memakai h1 live + nav stepper. */}
        <div data-testid="wizard-progress" aria-hidden className="mt-5">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <p className="text-xs font-semibold uppercase tracking-[0.08em] text-primary">
              {to.progressLabel.replace('{n}', String(step))}
            </p>
            <p className="text-xs font-medium text-muted-foreground">
              {step < totalSteps ? to.nextStep.replace('{label}', to.steps[step + 1]) : to.lastStep}
            </p>
          </div>
          <p className="mt-1 text-lg font-semibold leading-tight tracking-tight sm:text-xl">{to.steps[step]}</p>
          <div className="mt-3 h-1 w-full overflow-hidden rounded-full bg-muted">
            <span className="block h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${(step / totalSteps) * 100}%` }} />
          </div>
        </div>

        <nav data-testid="wizard-stepper" aria-label={to.stepperLabel} className="mt-5 hidden sm:block">
          {/* FORM-UX (1 Nov): 7 langkah tidak muat sebagai label samping , dulu
              label meluber menimpa lingkaran berikutnya. Sekarang chip vertikal:
              lingkaran di atas, nama di bawah (maks 2 baris + title), konektor
              fleksibel , rapi di lebar apa pun. */}
          <div className="flex items-start">
            {Array.from({ length: totalSteps }).map((_, i) => {
              const n = i + 1;
              const done = n < step;
              const current = n === step;
              const upcoming = n === step + 1;
              return (
                <Fragment key={i}>
                  <button
                    type="button"
                    data-testid={`onb-chip-${n}`}
                    title={to.steps[n]}
                    aria-current={current ? 'step' : undefined}
                    aria-label={to.stepAria.replace('{n}', String(n)).replace('{label}', to.steps[n])}
                    disabled={n > step}
                    onClick={() => { if (n <= (step || 1)) setStep(n); }}
                    className={`group flex min-w-0 flex-1 flex-col items-center gap-1.5 rounded px-0.5 text-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${n > step ? 'cursor-default' : 'cursor-pointer'}`}
                  >
                    <span aria-hidden className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-xs font-semibold transition-colors ${done ? 'border-primary bg-primary/15 text-primary' : current ? 'border-primary bg-primary text-primary-foreground' : upcoming ? 'border-primary/40 bg-accent text-accent-foreground' : 'border-border bg-card text-muted-foreground group-hover:border-primary/40'}`}>
                      {done ? <Check className="h-4 w-4" strokeWidth={2.5} /> : n}
                    </span>
                    <span aria-hidden className={`text-xs leading-tight ${done || current ? 'text-foreground' : 'text-muted-foreground'} ${current ? 'font-semibold' : 'font-medium'}`}>
                      {to.steps[n]}
                    </span>
                  </button>
                  {n < totalSteps && (
                    <span aria-hidden className={`mt-4 h-px min-w-2 flex-1 ${done ? 'bg-primary' : 'bg-border'}`} />
                  )}
                </Fragment>
              );
            })}
          </div>
        </nav>
      </CardHeader>
      <CardContent className="px-0 pb-0">
        {step === 1 && <StepBusiness tenant={tenant} onCreated={handleBusinessSaved} onNext={() => advanceTo(2)} />}
        {step === 2 && <StepAgentConfig tenant={tenant} onNext={() => advanceTo(3)} onBack={() => setStep(1)} />}
        {step === 3 && <StepKnowledge tenant={tenant} onNext={() => advanceTo(4)} onBack={() => setStep(2)} />}
        {step === 4 && <StepPersona tenant={tenant} onNext={() => advanceTo(5)} onBack={() => setStep(3)} />}
        {step === 5 && <StepTrialCall tenant={tenant} onNext={() => advanceTo(6)} onBack={() => setStep(4)} />}
        {step === 6 && (
          <StepPublish tenant={tenant} onBack={() => setStep(5)} onPublished={() => setStep(7)} />
        )}
        {step === 7 && <StepWhatsapp tenant={tenant} />}
      </CardContent>
    </Card>
  );
}

export default function OnboardingPage() {
  const prelaunch = usePrelaunch();
  const { t } = useT();
  if (prelaunch) return <ComingSoon resume />;
  return (
    <Suspense fallback={
      <Card><CardContent className="flex flex-col items-center gap-3 p-6 sm:p-8"><div className="h-6 w-6 animate-spin motion-reduce:animate-none rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={t.auth.onboarding.loadingAria} /><p className="text-sm text-muted-foreground">{t.common.state.loading}</p></CardContent></Card>
    }>
      <OnboardingInner />
    </Suspense>
  );
}
