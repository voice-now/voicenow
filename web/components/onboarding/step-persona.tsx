'use client';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, Volume2 } from 'lucide-react';
import { getSupabase } from '@/lib/supabase';
import { apiFetchBlob } from '@/lib/api';
import { PersonaPreviewCache, playPreview, stopPreview } from '@/lib/previewAudio';
import WizardNav from '@/components/onboarding/wizard-nav';
import { useT } from '@/lib/i18n/use-t';
import { usePersonas, type Persona } from '@/lib/queries';
import {
  personaAccent,
  personaDisplay,
  recommendedPersonas,
} from '@/lib/persona-cards';
import { PersonaAvatar } from '@/components/admin/PersonaAvatar';
import { cn } from '@/lib/utils';

// Langkah 3: Persona & suara — dipisah dari halaman uji panggilan (laporan uji
// user 20 Sep #2). Preview PRA-REKAM (#4): server menyimpan mp3 di disk
// (cache/persona_previews), komponen meng-cache blob-nya in-memory dan memuat
// semua contoh di background begitu daftar persona siap — klik "Dengarkan"
// memutar instan tanpa request TTS baru. Memilih persona otomatis memutar
// contoh di bahasa bawaan persona (native_locale).

// Kartu persona tanpa visual (foto/inisial dihapus Okt 2026): nama + deskripsi
// + tombol dengarkan saja. File JPG di /public/personas/ dibiarkan (dipakai
// halaman lain bila ada), mapping PERSONA_AVATARS dihapus.

function defaultLocale(p: Persona): 'id' | 'en' {
  return p.native_locale === 'en' ? 'en' : 'id';
}

/** Locale preview = bahasa default tenant; fallback native bila persona tak mendukungnya. */
function previewLocale(p: Persona, tenantLang: string): 'id' | 'en' {
  if (tenantLang === 'en' || tenantLang === 'id') {
    const supported = (p.languages ?? []).some((l) => l.locale === tenantLang);
    if (supported) return tenantLang;
  }
  return defaultLocale(p);
}

function isFallback(p: Persona, tenantLang: string): boolean {
  if (tenantLang !== 'id' && tenantLang !== 'en') return false;
  return previewLocale(p, tenantLang) !== tenantLang;
}

export default function StepPersona({
  tenant,
  onNext,
  onBack,
}: {
  tenant?: any;
  onNext?: () => void;
  onBack?: () => void;
}) {
  const { t } = useT();
  const tp = t.onboarding.persona;
  const { data: personasResp, isError: personasError, isLoading: personasLoading } = usePersonas();
  const personas = useMemo<Persona[]>(() => personasResp?.personas ?? [], [personasResp]);
  const [personaId, setPersonaId] = useState<string>(() => String(tenant?.agent_config?.persona_id ?? ''));
  const [listening, setListening] = useState<string | null>(null);
  const [playErr, setPlayErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState('');
  const previewCache = useRef(new PersonaPreviewCache()).current;
  // ONB-A1 follow-up (PREVIEW-CANCEL-06): tiket generasi permintaan dengarkan —
  // hanya play yang tiketnya masih terbaru boleh mengubah state UI.
  const playSeq = useRef(0);
  // Batalkan pending intent + hentikan preview berbunyi: unmount, ganti
  // tenant/bahasa, ganti persona terpilih. Kelanjutan ensureBlob lama tidak
  // boleh memutar audio lama, memunculkan error basi, atau menyapu spinner
  // permintaan yang lebih baru.
  const cancelPendingPlay = useCallback(() => {
    playSeq.current += 1;
    stopPreview();
  }, []);
  // Existing saved identity may resume even when the catalog is temporarily unavailable.
  const hasPersona = !!personaId && (personaId === tenant?.agent_config?.persona_id
    || personas.some((p) => p.id === personaId));
  const tenantLang = String(tenant?.agent_config?.language || 'id');

  useEffect(() => {
    if (!personaId) setPersonaId(String(tenant?.agent_config?.persona_id ?? ''));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant?.id]);

  // ONB-A1: pindah langkah/route (unmount) → preview yang berbunyi WAJIB berhenti,
  // dan intent dengarkan yang tertunda dibatalkan.
  useEffect(() => () => cancelPendingPlay(), [cancelPendingPlay]);

  // Ganti tenant/bahasa → intent dengarkan lama berbeda konteks: batalkan
  // (spinner lama ikut dibersihkan agar Listen baru tidak terblokir).
  useEffect(() => {
    cancelPendingPlay();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- spinner milik play yang justru dibatalkan, bukan sinkronisasi baru
    setListening(null);
  }, [tenant?.id, tenantLang, cancelPendingPlay]);

  async function ensureBlob(p: Persona, locale: 'id' | 'en'): Promise<Blob> {
    const key = `${p.id}:${locale}`;
    let blob = previewCache.get(key);
    if (!blob) {
      blob = await apiFetchBlob(`/api/personas/${p.id}/preview`, { params: { locale } });
      previewCache.set(key, blob);
    }
    return blob;
  }

  // Pra-rekam: muat contoh semua persona dalam bahasa default tenant di
  // background (berurutan, lembut ke server) — klik pertama user sudah instan.
  useEffect(() => {
    if (personas.length === 0) return;
    let cancelled = false;
    (async () => {
      for (const p of personas) {
        try {
          await ensureBlob(p, previewLocale(p, tenantLang));
        } catch {
          // preview best-effort — pemilihan persona tetap bisa dilanjutkan
        }
        if (cancelled) return;
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [personas, tenantLang]);

  async function play(p: Persona, locale: 'id' | 'en') {
    // ONB-A1: guard klik ganda — dulu tanpa guard, dua preview bisa menyusun diri
    // dan berbunyi bersamaan (playPreview kini juga menghentikan yang lama).
    if (listening) return;
    const seq = ++playSeq.current;
    setListening(`${p.id}:${locale}`);
    setPlayErr(null);
    try {
      const blob = await ensureBlob(p, locale);
      if (blob.size === 0) throw new Error('empty preview blob');
      // Sudah dibatalkan (unmount/ganti tenant/persona): jangan memutar dan jangan
      // menyentuh state permintaan yang lebih baru.
      if (playSeq.current !== seq) return;
      await playPreview(URL.createObjectURL(blob));
    } catch {
      if (playSeq.current === seq) setPlayErr(tp.previewFailed);
    } finally {
      if (playSeq.current === seq) setListening(null);
    }
  }

// Pilih persona = pilih saja (tanpa memutar). Contoh diputar lewat tombol
// Dengarkan per kartu (pola snapshot) — gesture eksplisit, tanpa autoplay.
function handleSelect(p: Persona) {
  if (personaId === p.id) return; // satu pilihan wajib — klik ulang tidak mengosongkan (VP-01)
  cancelPendingPlay();
  setListening(null);
  setPersonaId(p.id);
  setErr('');
}

  // Filter: utamakan persona yang mendukung bahasa default tenant; bila tak
  // ada yang cocok, tampilkan semua (fallback native per card + badge).
  const visiblePersonas = useMemo(() => {
    if (tenantLang !== 'id' && tenantLang !== 'en') return personas;
    const matching = personas.filter((p) => (p.languages ?? []).some((l) => l.locale === tenantLang));
    return matching.length > 0 ? matching : personas;
  }, [personas, tenantLang]);

  const vertical = String(tenant?.vertical || tenant?.agent_config?.vertical || 'villa');
  const shortlist = useMemo(
    () => recommendedPersonas(visiblePersonas, vertical, personaId),
    [visiblePersonas, vertical, personaId],
  );
  const [showAll, setShowAll] = useState(false);
  const shownPersonas = showAll || shortlist.length === 0 ? visiblePersonas : shortlist;

  function PersonaCard({ p }: { p: Persona }) {
    const selected = personaId === p.id;
    const locale = previewLocale(p, tenantLang);
    const fallback = isFallback(p, tenantLang);
    const disp = personaDisplay(p);
    return (
      <div
        key={p.id}
        data-testid={`persona-option-${p.slug}`}
        className={cn(
          'relative rounded-xl border p-3 text-left text-sm transition-all focus-within:outline-none focus-within:ring-2 focus-within:ring-ring',
          selected ? 'border-primary bg-primary/5' : 'border-input hover:border-primary/40',
        )}
      >
        <button
          type="button"
          aria-pressed={selected}
          onClick={() => handleSelect(p)}
          className="flex w-full items-center gap-3 pr-8 text-left"
        >
          <PersonaAvatar avatarKey={p.avatar_key} avatarPath={p.avatar_path} name={p.name} size={48} allowLegacyPhoto />
          <span className="min-w-0 flex-1">
            <span className={cn('block text-[13px] font-semibold leading-tight', selected && 'text-primary')}>{disp.short}</span>
            <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">{disp.role}</span>
            <span className="mt-1 inline-flex items-center gap-1 rounded-full border border-border bg-secondary/60 px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
              {personaAccent(p, tp.accentId, tp.accentEn)}
              {fallback ? ` · ${tp.fallbackTag}` : ''}
            </span>
          </span>
        </button>
        <span
          aria-hidden
          className={cn(
            'pointer-events-none absolute right-3 top-3 flex h-5 w-5 items-center justify-center rounded-full border',
            selected ? 'border-primary bg-primary text-primary-foreground' : 'border-input bg-background text-transparent',
          )}
        >
          <Check className="h-3 w-3" strokeWidth={3} />
        </span>
        <span className="mt-2 flex flex-wrap gap-1.5">
          <button
            type="button"
            data-testid={`persona-listen-${p.slug}`}
            onClick={() => void play(p, locale)}
            className="inline-flex min-h-[44px] items-center gap-1 rounded-md border border-input bg-background px-2 text-xs font-medium transition-colors hover:bg-accent"
          >
            <Volume2 className="h-3.5 w-3.5" aria-hidden />
            {listening === `${p.id}:${locale}` ? tp.listening : tp.listen}
          </button>
        </span>
        {selected ? (
          <span className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-semibold text-primary">
            <Check className="h-3 w-3" aria-hidden />
            {tp.selected}
          </span>
        ) : null}
      </div>
    );
  }

  async function handleNext() {
    if (saving) return;
    if (!hasPersona) {
      setErr(tp.required);
      document.getElementById('persona-picker')?.focus();
      return;
    }
    setSaving(true);
    setErr('');
    try {
      if (!tenant?.id) {
        throw new Error(t.onboarding.nav.tenantNotFound);
      }
      const supabase = getSupabase();
      const { data: fresh, error: fetchErr } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
      if (fetchErr) throw fetchErr;
      if (!fresh) throw new Error(t.onboarding.nav.tenantNotFound);
      const merged = { ...(fresh.agent_config || {}), onboarding_step: 4 };
      if (personaId) merged.persona_id = personaId;
      const { error: updErr } = await supabase
        .from('tenants')
        .update({ agent_config: merged, updated_at: new Date().toISOString() })
        .eq('id', tenant.id);
      if (updErr) throw updErr;
      onNext?.();
    } catch (e: any) {
      setErr(e.message || String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div data-testid="wizard-step-persona" className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 space-y-4 px-6 pb-7 sm:px-8 sm:pb-8">
        {playErr ? <p className="text-sm text-destructive" role="alert" data-testid="persona-preview-error">{playErr}</p> : null}
        {visiblePersonas.length > 0 ? (
          <div id="persona-picker" data-testid="persona-picker" role="group" aria-label={tp.title} aria-describedby="persona-required" tabIndex={-1} className="space-y-2">
            <div className="space-y-0.5">
              <p className="text-sm font-medium">{tp.title}</p>
              <p className="text-xs text-muted-foreground">{tp.sub}</p>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {shownPersonas.map((p) => (
                <PersonaCard key={p.id} p={p} />
              ))}
            </div>
            {!showAll && visiblePersonas.length > shortlist.length ? (
              <button
                type="button"
                data-testid="persona-show-all"
                aria-expanded="false"
                aria-controls="persona-catalog"
                onClick={() => setShowAll(true)}
                className="mt-2 inline-flex min-h-[44px] items-center text-sm font-medium text-primary hover:underline"
              >
                {tp.showAll.replace('{n}', String(visiblePersonas.length))}
              </button>
            ) : null}
            {showAll ? (
              <div id="persona-catalog" data-testid="persona-catalog" className="mt-1">
                <button
                  type="button"
                  data-testid="persona-show-rec"
                  aria-expanded="true"
                  aria-controls="persona-catalog"
                  onClick={() => setShowAll(false)}
                  className="inline-flex min-h-[44px] items-center text-sm font-medium text-primary hover:underline"
                >
                  ← {tp.showRec}
                </button>
              </div>
            ) : null}
            <p id="persona-required" className="text-xs text-muted-foreground">{hasPersona ? tp.pickHint : tp.required}</p>
          </div>
        ) : personasLoading ? (
          // RUX-V3: dulu state memuat menampilkan "belum ada persona aktif" — persis di
          // titik pengguna menaruh kepercayaan, layar justru menyiratkan produk kosong.
          <div className="grid gap-2 sm:grid-cols-2" aria-hidden data-testid="persona-skeleton">
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="rounded-xl border p-3">
                <div className="flex items-start gap-3">
                  <span className="h-[52px] w-[52px] shrink-0 animate-pulse rounded-xl bg-muted" />
                  <span className="flex-1 space-y-2 pt-1">
                    <span className="block h-3 w-1/2 animate-pulse rounded bg-muted" />
                    <span className="block h-3 w-4/5 animate-pulse rounded bg-muted" />
                  </span>
                </div>
              </div>
            ))}
          </div>
        ) : personasError ? (
          <p className="text-xs text-muted-foreground">{tp.loadFailed}</p>
        ) : (
          <p className="text-xs text-muted-foreground">{tp.none}</p>
        )}

        {err && <p role="alert" className="text-sm text-destructive" data-testid="persona-error">{err}</p>}
      </div>

      <WizardNav
        onBack={onBack}
        nextLabel={t.onboarding.nav.saveNext}
        onNext={handleNext}
        loading={saving}
        loadingLabel={t.common.actions.saving}
        nextTestId="persona-next"
      />
    </div>
  );
}
