'use client';
import { useState } from 'react';
import { Briefcase, Building2, Store, Stethoscope, Truck, UtensilsCrossed, TriangleAlert } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { getSupabase } from '@/lib/supabase';
import SelectCard from '@/components/onboarding/select-card';
import WizardNav from '@/components/onboarding/wizard-nav';
import RegionPicker, { type RegionValue } from '@/components/onboarding/region-picker';
import { defaultZoneForProvince, displayLocation, matchLegacyCity } from '@/lib/regions';
import { HOURS_ZONES } from '@/lib/business-hours';
import { focusFirstField } from '@/components/ui/field-error';
import { useT } from '@/lib/i18n/use-t';

// BT-05: taksonomi tipe bisnis = 6 use case halaman marketing /use-case
// (ikon konsisten dgn use-case-index.tsx). sales_meeting tidak di daftar —
// tetap valid di DB untuk tenant lama, tapi tak ditawarkan ke user baru.
// id = nilai kolom tenants.vertical — jangan diterjemahkan; label/desc dari kamus.
const VERTICALS = [
  { id: 'villa', Icon: Building2 },
  { id: 'restaurant', Icon: UtensilsCrossed },
  { id: 'clinic', Icon: Stethoscope },
  { id: 'retail', Icon: Store },
  { id: 'properti', Icon: Briefcase },
  { id: 'logistik', Icon: Truck },
] as const;

// Temuan uji 20 Sep #1: template alur panggilan TIDAK dipilih ulang di langkah
// lain — mengikuti jenis bisnis di sini (dua grid kartu berisi pilihan yang
// hampir sama = duplikasi bagi user). Nilai lama step-callflow (workflow_template)
// tetap tersimpan, jadi publish & dashboard tidak berubah.
const TEMPLATE_BY_VERTICAL: Record<string, string> = {
  villa: 'villa',
  restaurant: 'restoran',
  clinic: 'klinik',
  retail: 'retail',
  properti: 'kustom',
  logistik: 'kustom',
};

// Register sapaan, bahasa agen, dan nomor admin pindah ke langkah 2
// (step-agent-config, 1 Nov 2026) — langkah 1 kini profil bisnis saja.

function initialRegion(cfg: Record<string, any>): RegionValue {
  const loc = (cfg.location || {}) as { province_id?: string; city_id?: string };
  if (loc.province_id) return { provinceId: String(loc.province_id), cityId: String(loc.city_id || '') };
  const legacy = String(cfg.address || '');
  return matchLegacyCity(legacy) || { provinceId: '', cityId: '' };
}

// Langkah 1: Profil bisnis — nama + jenis wajib; provinsi/kota/zona opsional.
// Membuat tenant draft bila belum ada, else update.
export default function StepBusiness({
  tenant,
  onCreated,
  onNext,
  onBack,
}: {
  tenant?: any;
  onCreated?: (tenant: any) => void;
  onNext?: () => void;
  onBack?: () => void;
}) {
  const { t } = useT();
  const tb = t.onboarding.business;
  const cfg = tenant?.agent_config || {};
  const [name, setName] = useState(() => String(cfg.agent_name || tenant?.name || ''));
  const [vertical, setVertical] = useState<string | null>(() => tenant?.vertical || cfg.vertical || null);
  const [region, setRegion] = useState<RegionValue>(() => initialRegion(cfg));
  const [zone, setZone] = useState<string>(() => String(cfg.zone || ''));
  const [zoneChanged, setZoneChanged] = useState(() => !!cfg.zone);
  const [nameErr, setNameErr] = useState('');
  const [verticalErr, setVerticalErr] = useState('');
  const [err, setErr] = useState('');
  const [saving, setSaving] = useState(false);

  // A saved legacy type remains valid; new tenants must choose a listed type.
  const hasVertical = !!vertical && (VERTICALS.some((v) => v.id === vertical)
    || (!!tenant?.id && vertical === 'sales_meeting'));

  const locationText = displayLocation(region.provinceId, region.cityId);
  const effZone = zone || defaultZoneForProvince(region.provinceId);

  function handleRegion(v: RegionValue) {
    setRegion(v);
    if (!zoneChanged) setZone('');
  }

  async function handleNext() {
    if (saving) return;
    // FORM-UX (1 Nov 2026): tombol TIDAK dinonaktifkan — semua field wajib
    // divalidasi sekaligus saat klik, user melihat SEMUA yang kurang dalam
    // satu ketukan + fokus ke field pertama yang salah.
    const nameInvalid = !name.trim();
    const verticalInvalid = !hasVertical;
    setNameErr(nameInvalid ? tb.nameRequired : '');
    setVerticalErr(verticalInvalid ? tb.verticalRequired : '');
    if (nameInvalid || verticalInvalid) {
      focusFirstField([nameInvalid ? 'biz-name' : '', verticalInvalid ? 'biz-vertical' : ''].filter(Boolean));
      return;
    }
    setVerticalErr('');
    setSaving(true);
    setErr('');
    try {
      const supabase = getSupabase();
      const { data: { session } } = await supabase.auth.getSession();
      if (!session) {
        window.location.href = '/login';
        return;
      }
      const payload = {
        agent_name: name.trim(),
        address: locationText,
        zone: effZone,
        location: region.provinceId
          ? { province_id: region.provinceId, city_id: region.cityId || null }
          : null,
        ...(vertical ? { vertical, workflow_template: TEMPLATE_BY_VERTICAL[vertical] || 'kustom' } : {}),
      };
      // Single-business install: claim (or resume) the one business before the
      // wizard edits it, so onboarding never creates a second tenant or hides a
      // refusal behind a generic error.
      let effectiveTenant = tenant;
      if (!effectiveTenant?.id) {
        const { ensureInstallIdentity, InstallBlockedError } = await import('@/lib/install');
        const ensured = await ensureInstallIdentity();
        if (ensured && ['refused', 'disabled', 'needs_email'].includes(ensured.status)) {
          const code = ensured.status === 'disabled'
            ? 'signup_disabled'
            : ensured.status === 'refused'
              ? 'install_claimed'
              : 'email_not_verified';
          throw new InstallBlockedError(ensured.status, code, ensured.message ?? 'install-refused');
        }
        const { data: claimed } = await supabase
          .from('tenants')
          .select('*')
          .eq('owner_id', session.user.id)
          .neq('status', 'deleted')
          .order('created_at', { ascending: true })
          .limit(1);
        if (claimed?.[0]) effectiveTenant = claimed[0] as unknown as typeof tenant;
      }
      if (effectiveTenant?.id) {
        const { data: fresh, error: fetchErr } = await supabase.from('tenants').select('*').eq('id', effectiveTenant.id).single();
        if (fetchErr) throw fetchErr;
        if (!fresh) throw new Error(t.onboarding.nav.tenantNotFound);
        const merged = { ...(fresh.agent_config || {}), ...payload, onboarding_step: 1 };
        const { data: updated, error: updErr } = await supabase
          .from('tenants')
          .update({
            name: name.trim(),
            ...(vertical ? { vertical } : {}),
            agent_config: merged,
            updated_at: new Date().toISOString(),
          })
          .eq('id', effectiveTenant.id)
          .select('*')
          .single();
        if (updErr) throw updErr;
        onCreated?.(updated || { ...fresh, agent_config: merged });
      } else {
        const agent_config: Record<string, unknown> = {
          ...payload,
          // Default bahasa sementara — langkah 2 (konfigurasi agen) yang menulis
          // pilihan user; Persona (langkah 4) = sumber tunggal voice (docs/25 D1).
          language: 'id',
          onboarding_step: 1,
        };
        const { data, error } = await supabase
          .from('tenants')
          .insert({
            owner_id: session.user.id,
            name: name.trim(),
            vertical,
            status: 'draft',
            agent_config,
          })
          .select('*')
          .single();
        if (error) {
          // LF-017: one owner = one business. A refused insert usually means the business
          // already exists (second tab, double submit) — resume it instead of failing.
          const { data: existing } = await supabase.from('tenants').select('id')
            .eq('owner_id', session.user.id).neq('status', 'deleted').limit(1);
          if (existing?.length) { window.location.assign('/onboarding'); return; }
          throw error;
        }
        // LF-054: trigger set_tenant_claim menulis tenant_id ke app_metadata saat
        // tenant dibuat; JWT lama belum membawanya dan container menolak token
        // tanpa klaim tenant (langkah QR). Ambil token baru sekarang.
        await supabase.auth.refreshSession().catch(() => undefined);
        onCreated?.(data);
      }
      onNext?.();
    } catch (e: unknown) {
      // LF-037: no raw database/server text in the wizard; details stay in the console.
      console.error(e);
      const blocked = e as { name?: string; code?: string } | null;
      if (blocked && blocked.name === 'InstallBlockedError') {
        window.location.assign(`/signup?error=${encodeURIComponent(blocked.code || 'install_claimed')}`);
        return;
      }
      setErr(e instanceof Error && e.message === t.onboarding.nav.tenantNotFound ? e.message : t.common.httpError.generic);
    } finally {
      setSaving(false);
    }
  }

  const hasError = !!nameErr;

  return (
    <div data-testid="wizard-step-business" className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 space-y-4 px-6 pb-7 sm:px-8 sm:pb-8">
        <div className={`space-y-2 ${hasError ? 'has-error' : ''}`}>
          <Label htmlFor="biz-name">{tb.nameLabel} <span className="text-destructive" aria-hidden>*</span></Label>
          <Input
            id="biz-name"
            data-testid="biz-name"
            value={name}
            onChange={(e) => { setName(e.target.value); if (e.target.value.trim()) setNameErr(''); }}
            required
            aria-describedby="biz-name-err"
            aria-invalid={hasError}
            placeholder={tb.namePlaceholder}
            className={hasError ? 'border-destructive focus-visible:ring-destructive' : ''}
          />
          {hasError && (
            <p id="biz-name-err" data-testid="biz-name-err" role="alert" className="flex items-start gap-1.5 text-sm text-destructive">
              <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <span>{nameErr}</span>
            </p>
          )}
        </div>

        <div className="space-y-2">
          <span className="text-sm font-medium">{tb.verticalLabel} <span className="text-destructive" aria-hidden>*</span></span>
          <div id="biz-vertical" role="group" aria-label={tb.verticalLabel} aria-describedby="biz-vertical-err" aria-invalid={!!verticalErr} tabIndex={-1} className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {VERTICALS.map(({ id, Icon }) => (
              <SelectCard
                key={id}
                testId={`vertical-${id}`}
                selected={vertical === id}
                onSelect={() => { setVertical(id); setVerticalErr(''); }}
                icon={<Icon className="h-5 w-5" aria-hidden />}
                title={tb.verticals[id].label}
                desc={tb.verticals[id].desc}
              />
            ))}
          </div>
          {(!hasVertical || verticalErr) && <p id="biz-vertical-err" data-testid="biz-vertical-err" role={verticalErr ? 'alert' : 'status'} className={verticalErr ? 'text-sm text-destructive' : 'text-xs text-muted-foreground'}>{verticalErr || tb.verticalRequired}</p>}
          <p className="text-xs text-muted-foreground">{tb.flowNote}</p>
        </div>

        <RegionPicker value={region} onChange={handleRegion} />

        <div className="grid gap-4 md:grid-cols-2 md:items-start">
          <div className="space-y-2">
            <Label htmlFor="biz-zone">{tb.zoneLabel} <span className="font-normal text-muted-foreground">({tb.region.optional})</span></Label>
            <div className="grid grid-cols-3 gap-2" role="group" aria-label={tb.zoneLabel}>
              {HOURS_ZONES.map((z) => (
                <button
                  key={z}
                  type="button"
                  data-testid={`biz-zone-${z}`}
                  aria-pressed={effZone === z}
                  onClick={() => { setZone(z); setZoneChanged(true); }}
                  className={`min-h-[44px] rounded-md border text-sm font-medium ${effZone === z ? 'border-primary bg-primary/10 text-primary' : 'border-input text-muted-foreground'}`}
                >
                  {z}
                </button>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">{tb.zoneHint}</p>
          </div>
        </div>

        {err && <p className="text-sm text-destructive" data-testid="biz-error">{err}</p>}
      </div>
      <WizardNav
        onBack={onBack}
        nextLabel={t.onboarding.nav.saveNext}
        onNext={handleNext}
        loading={saving}
        loadingLabel={t.common.actions.saving}
        nextTestId="business-next"
      />
    </div>
  );
}
