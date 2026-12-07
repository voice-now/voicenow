'use client';
import { useState } from 'react';
import { Hand, Minus, UserCheck, Users, TriangleAlert } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { getSupabase } from '@/lib/supabase';
import SelectCard from '@/components/onboarding/select-card';
import WizardNav from '@/components/onboarding/wizard-nav';
import { businessNameForSpeech } from '@/lib/greeting-preview';
import { displayLocation } from '@/lib/regions';
import { useT } from '@/lib/i18n/use-t';

// Langkah 2 (1 Nov 2026 — pisah dari langkah 1 yang dulu memadatkan profil +
// konfigurasi dalam <details>): konfigurasi agen — register sapaan, bahasa
// utama, nomor WhatsApp admin. Semua opsional dengan default yang masuk akal,
// jadi langkah ini ringan dan bisa dilewati cepat.

// TRL-05: normalisasi nomor WhatsApp admin ke bentuk 62… (tanpa +).
// Mengembalikan null bila tidak masuk akal sebagai nomor Indonesia.
// ponytail: cukup digit + awalan 62/0 — tidak perlu library telepon, dan DB
// sengaja tanpa constraint format (lihat migrasi 20260923120000_profiles_phone.sql).
export function normalizeAdminPhone(raw: string): string | null {
  const digits = raw.replace(/\D/g, '');
  const e164 = digits.startsWith('62')
    ? digits
    : digits.startsWith('0')
      ? `62${digits.slice(1)}`
      : '';
  return e164.length >= 10 && e164.length <= 15 ? e164 : null;
}

// FX-05: register sapaan — nilai = ADDRESS_REGISTERS backend
// (src/prompts/templates.py); default profesional (keputusan owner 29 Sep,
// dulu semua tenant memakai "Kak" via fallback).
const REGISTERS = [
  { id: 'profesional', Icon: UserCheck },
  { id: 'netral', Icon: Minus },
  { id: 'bapak_ibu', Icon: Users },
  { id: 'kak', Icon: Hand },
] as const;

// Bahasa default agen — nilai = VALID_LANGUAGES backend
// (src/control_plane/provision.py); onboarding hanya menawarkan id/en,
// 'auto' dipertahankan untuk tenant lama (kompatibel mundur).
const LANG_OPTIONS = [
  { id: 'id', Icon: Users },
  { id: 'en', Icon: UserCheck },
] as const;

// Contoh sapaan sadar-waktu (pola snapshot beku) — sama dgn langkah 1.
function greetingSample(name: string, location: string): string {
  const biz = businessNameForSpeech(name) || name.trim();
  const hh = new Date().getHours();
  const salam = hh < 11 ? 'Selamat pagi' : hh < 15 ? 'Selamat siang' : hh < 19 ? 'Selamat sore' : 'Selamat malam';
  return `\u201c${salam}! Anda menghubungi ${biz}${location ? ` di ${location}` : ''}. Ada yang bisa saya bantu?\u201d`;
}

export default function StepAgentConfig({
  tenant,
  onNext,
  onBack,
}: {
  tenant?: any;
  onNext?: () => void;
  onBack?: () => void;
}) {
  const { t } = useT();
  const tb = t.onboarding.business;
  const cfg = tenant?.agent_config || {};
  const [register, setRegister] = useState<string>(() => String(cfg.address_register || 'profesional'));
  const [language, setLanguage] = useState<string>(() => {
    const saved = String(cfg.language || '');
    return saved === 'id' || saved === 'en' || saved === 'auto' ? saved : 'id';
  });
  // TRL-05: nomor WhatsApp admin — opsional, tersimpan di profiles.phone (bukan tenants),
  // jadi tidak ikut di-prefill dari tenant. Kosong = tidak menimpa nilai yang sudah ada.
  const [phone, setPhone] = useState('');
  const [phoneErr, setPhoneErr] = useState('');
  const [err, setErr] = useState('');
  const [saving, setSaving] = useState(false);

  const bizName = String(cfg.agent_name || tenant?.name || '');
  const locationText = String(cfg.address || '');
  const showPreview = !!bizName.trim() && language === 'id';

  async function handleNext() {
    if (saving) return;
    // Nomor admin opsional: kosong lolos apa adanya, terisi tapi ngawur ditahan di sini.
    const phoneNorm = phone.trim() ? normalizeAdminPhone(phone) : '';
    if (phoneNorm === null) {
      setPhoneErr(tb.phoneInvalid);
      document.getElementById('biz-phone')?.focus();
      return;
    }
    setPhoneErr('');
    setSaving(true);
    setErr('');
    try {
      const supabase = getSupabase();
      const { data: { session } } = await supabase.auth.getSession();
      if (!session) {
        window.location.href = '/login';
        return;
      }
      if (phoneNorm) {
        // Baris profiles selalu ada (trigger on_auth_user_created) & RLS profiles_update_own
        // membatasi ke baris sendiri. Galat di sini sengaja tidak menahan onboarding —
        // nomor ini pelengkap, bukan syarat (mis. saat kolom belum ada di deploy yang tertinggal).
        await supabase.from('profiles').update({ phone: phoneNorm }).eq('id', session.user.id);
      }
      if (tenant?.id) {
        const { data: fresh, error: fetchErr } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
        if (fetchErr) throw fetchErr;
        if (!fresh) throw new Error(t.onboarding.nav.tenantNotFound);
        const merged = { ...(fresh.agent_config || {}), address_register: register, language };
        const { data: updated, error: updErr } = await supabase
          .from('tenants')
          .update({ agent_config: merged, updated_at: new Date().toISOString() })
          .eq('id', tenant.id)
          .select('*')
          .single();
        if (updErr) throw updErr;
      }
      // Tanpa tenant (belum lewat langkah 1): pilihan hanya disimpan lokal —
      // langkah 1 yang membuat tenant, lalu langkah ini selalu berikutnya.
      onNext?.();
    } catch (e: any) {
      setErr(e.message || String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div data-testid="wizard-step-agent-config" className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 space-y-4 px-6 pb-7 sm:px-8 sm:pb-8">
        <div className="space-y-2">
          <span className="text-sm font-medium">{tb.registerLabel}</span>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {REGISTERS.map(({ id, Icon }) => (
              <SelectCard
                key={id}
                testId={`biz-register-${id}`}
                selected={register === id}
                onSelect={() => setRegister(id)}
                icon={<Icon className="h-5 w-5" aria-hidden />}
                title={tb.registers[id].label}
                desc={tb.registers[id].desc}
              />
            ))}
          </div>
          <p className="text-xs text-muted-foreground">{tb.registerHint}</p>
        </div>

        <div className="space-y-2">
          <span className="text-sm font-medium">{tb.languageLabel}</span>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {LANG_OPTIONS.map(({ id, Icon }) => (
              <SelectCard
                key={id}
                testId={`biz-lang-${id}`}
                selected={language === id}
                onSelect={() => setLanguage(id)}
                icon={<Icon className="h-5 w-5" aria-hidden />}
                title={t.common.agentLanguage[id]}
                desc={id === 'id' ? tb.languageIdDesc : tb.languageEnDesc}
              />
            ))}
            {language === 'auto' ? (
              <SelectCard
                testId="biz-lang-auto"
                selected
                onSelect={() => {}}
                icon={<UserCheck className="h-5 w-5" aria-hidden />}
                title={t.common.agentLanguage.auto}
                desc={tb.languageAutoNote}
              />
            ) : null}
          </div>
          <p className="text-xs text-muted-foreground">{tb.languageHint}</p>
        </div>

        {showPreview ? (
          <div data-testid="agent-config-preview" className="rounded-xl border bg-muted/40 p-4 text-sm leading-relaxed">
            <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{tb.greetingSample}</p>
            <p>{greetingSample(bizName, locationText)}</p>
          </div>
        ) : null}

        {/* TRL-05: nomor WhatsApp admin — opsional, disimpan ke profiles.phone untuk
            pengingat trial & bantuan. Bukan nomor yang dijawab agen. */}
        <div className={`space-y-2 ${phoneErr ? 'has-error' : ''}`}>
          <Label htmlFor="biz-phone" className="flex flex-wrap items-center gap-2">
            {tb.phoneLabel}
            <span className="rounded-full border border-border bg-secondary/50 px-2 py-0.5 text-[11px] font-normal text-muted-foreground">
              {tb.phoneOptional}
            </span>
          </Label>
          <Input
            id="biz-phone"
            data-testid="biz-phone"
            type="tel"
            inputMode="tel"
            autoComplete="tel"
            value={phone}
            onChange={(e) => { setPhone(e.target.value); if (phoneErr) setPhoneErr(''); }}
            placeholder={tb.phonePlaceholder}
            aria-describedby={phoneErr ? 'biz-phone-err' : 'biz-phone-hint'}
            aria-invalid={!!phoneErr}
            className={phoneErr ? 'border-destructive focus-visible:ring-destructive' : ''}
          />
          {phoneErr ? (
            <p id="biz-phone-err" data-testid="biz-phone-err" role="alert" className="flex items-start gap-1.5 text-sm text-destructive">
              <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{phoneErr}</span>
            </p>
          ) : (
            <p id="biz-phone-hint" className="text-xs text-muted-foreground">{tb.phoneHint}</p>
          )}
        </div>

        {err && <p className="text-sm text-destructive" data-testid="agent-config-error">{err}</p>}
      </div>
      <WizardNav
        onBack={onBack}
        nextLabel={t.onboarding.nav.saveNext}
        onNext={handleNext}
        loading={saving}
        loadingLabel={t.common.actions.saving}
        nextTestId="agent-config-next"
      />
    </div>
  );
}
