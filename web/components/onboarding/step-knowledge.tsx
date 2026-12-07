'use client';
import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Progress } from '@/components/ui/progress';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Label } from '@/components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { getSupabase } from '@/lib/supabase';
import { getApiBase } from '@/lib/env';
import WizardNav from '@/components/onboarding/wizard-nav';
import HoursField, { type HoursFieldHandle } from '@/components/onboarding/hours-field';
import { useT } from '@/lib/i18n/use-t';
import { Clock3, BriefcaseBusiness, CalendarCheck, FileText } from 'lucide-react';

type RagDoc = {
  id: string;
  title: string;
  source_type?: string;
  source_id?: string | null;
  chunk_count?: number;
  chunks?: number;
  status?: string;
  created_at?: string;
};

const MAX_BYTES = 10 * 1024 * 1024;

// Layanan per vertikal (snapshot beku §2) — contoh yang bisa dipilih, tanpa
// menganggap fasilitas otomatis tersedia. id vertikal = tenants.vertical.
const SERVICES_BY_VERTICAL: Record<string, string[]> = {
  villa: ['Wi-Fi', 'Kolam renang', 'Parkir', 'Sarapan', 'AC', 'Dapur'],
  restaurant: ['Makan di tempat', 'Bawa pulang', 'Pesan antar', 'Reservasi meja', 'Menu vegetarian', 'Parkir'],
  clinic: ['Konsultasi', 'Pemeriksaan', 'Janji temu', 'Perawatan', 'Kunjungan langsung', 'Pembayaran non-tunai'],
  retail: ['Belanja di toko', 'Pesan online', 'Pengiriman', 'Ambil di toko', 'Retur produk', 'Pembayaran non-tunai'],
  properti: ['Jual properti', 'Sewa properti', 'Jadwal survei', 'Konsultasi unit', 'Info harga', 'Pengelolaan properti'],
  logistik: ['Pengiriman lokal', 'Antar kota', 'Ambil paket', 'Pelacakan', 'Pengiriman bisnis', 'Catat keluhan'],
};

// Cara pemesanan — nilai disimpan ke kb_basic.booking_mode (data baru,
// payload-kompatibel; dibaca langkah 2 + contoh respons, belum mengubah prompt).
const BOOKING_MODES = ['capture', 'chat', 'info'] as const;
export type BookingMode = typeof BOOKING_MODES[number];

export default function StepKnowledge({ tenant, onNext, onBack }: { tenant?: any; onNext?: () => void; onBack?: () => void }) {
  const { t } = useT();
  const tk = t.onboarding.knowledge;
  const [section, setSection] = useState(0);
  // --- kb_basic form ---
  // Info dasar: jam & deskripsi dipindah dari langkah 1 (profil) supaya langkah pertama ringan.
  // kb_basic.business_hours = yang dibaca prompt agen & KB provision; business_hours/description
  // di agent_config ikut disalin ke draft saat terbit (step-publish).
  const savedHours = String(tenant?.agent_config?.kb_basic?.business_hours || tenant?.agent_config?.business_hours || '');
  const [hours, setHours] = useState(savedHours);
  const [desc, setDesc] = useState(() => String(tenant?.agent_config?.description || ''));
  const kbSaved = (tenant?.agent_config?.kb_basic || {}) as Record<string, unknown>;
  const vertical = String(tenant?.vertical || tenant?.agent_config?.vertical || 'villa');
  const serviceOptions = SERVICES_BY_VERTICAL[vertical] || SERVICES_BY_VERTICAL.villa;
  const translatedServices = tk.serviceOptions[vertical as keyof typeof tk.serviceOptions] || tk.serviceOptions.villa;
  const serviceLabel = (value: string) => {
    const index = serviceOptions.indexOf(value);
    return index < 0 ? value : translatedServices[index] || value;
  };
  const [pickedServices, setPickedServices] = useState<string[]>(() => {
    const raw = String(kbSaved.services || '');
    return raw ? raw.split(',').map((s) => s.trim()).filter(Boolean).filter((s) => serviceOptions.includes(s)) : [];
  });
  const [servicesExtra, setServicesExtra] = useState(() => {
    const raw = String(kbSaved.services || '');
    return raw ? raw.split(',').map((s) => s.trim()).filter(Boolean).filter((s) => !serviceOptions.includes(s)).join(', ') : '';
  });
  const [services, setServices] = useState(() => String(kbSaved.services ?? ''));
  const [booking, setBooking] = useState<BookingMode>(() =>
    BOOKING_MODES.includes(kbSaved.booking_mode as BookingMode) ? (kbSaved.booking_mode as BookingMode) : 'capture',
  );
  const [savingBasic, setSavingBasic] = useState(false);
  const [errBasic, setErrBasic] = useState('');
  const hoursRef = useRef<HoursFieldHandle>(null);
  const hoursValidityRef = useRef({ valid: true });

  useEffect(() => {
    const kb = tenant?.agent_config?.kb_basic as Record<string, unknown> | undefined;
    if (kb) {
      if (kb.services !== undefined) {
        const raw = String(kb.services || '');
        const parts = raw ? raw.split(',').map((s) => s.trim()).filter(Boolean) : [];
        const opts = SERVICES_BY_VERTICAL[String(tenant?.vertical || tenant?.agent_config?.vertical || 'villa')] || SERVICES_BY_VERTICAL.villa;
        setPickedServices(parts.filter((s) => opts.includes(s)));
        setServicesExtra(parts.filter((s) => !opts.includes(s)).join(', '));
        setServices(raw);
      }
      if (BOOKING_MODES.includes(kb.booking_mode as BookingMode)) setBooking(kb.booking_mode as BookingMode);
    }
  }, [tenant?.agent_config?.kb_basic]);

  function servicesCombined(picked: string[], extra: string): string {
    return [...picked, ...extra.split(',').map((s) => s.trim()).filter(Boolean)].join(', ');
  }

  function toggleService(label: string) {
    const next = pickedServices.includes(label) ? pickedServices.filter((s) => s !== label) : [...pickedServices, label];
    setPickedServices(next);
    setServices(servicesCombined(next, servicesExtra));
  }

  function changeExtra(v: string) {
    setServicesExtra(v);
    setServices(servicesCombined(pickedServices, v));
  }

  // LF-037: no raw database/server text in the wizard; details stay in the console.
  const saveError = (e: unknown) => {
    console.error(e);
    setErrBasic(e instanceof Error && e.message === t.onboarding.nav.tenantNotFound ? e.message : t.common.httpError.generic);
  };

  async function persistKbBasic(hoursValue = hours) {
    if (!tenant?.id) {
      onNext?.();
      return;
    }
    setSavingBasic(true);
    setErrBasic('');
    try {
      const supabase = getSupabase();
      const { data: fresh, error: fetchErr } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
      if (fetchErr) throw fetchErr;
      if (!fresh) throw new Error(t.onboarding.nav.tenantNotFound);
      const base = (fresh.agent_config || {}) as Record<string, unknown>;
      const merged: Record<string, unknown> = {
        ...base,
        onboarding_step: 3,
        business_hours: hoursValue.trim(),
        description: desc.trim(),
        kb_basic: { ...((base.kb_basic as object) || {}), business_hours: hoursValue.trim(), services: services.trim(), booking_mode: booking },
      };
      const { error: updErr } = await supabase
        .from('tenants')
        .update({ agent_config: merged, updated_at: new Date().toISOString() })
        .eq('id', tenant.id);
      if (updErr) throw updErr;
      onNext?.();
    } catch (e: unknown) {
      saveError(e);
    } finally {
      setSavingBasic(false);
    }
  }

  async function handleSave() {
    if (!hoursValidityRef.current.valid) {
      setSection(0);
      requestAnimationFrame(() => hoursRef.current?.revealErrorsAndFocus());
      return;
    }
    await persistKbBasic();
  }
  function goToSection(next: number) {
    if (section === 0 && next > 0 && !hoursValidityRef.current.valid) {
      hoursRef.current?.revealErrorsAndFocus();
      return;
    }
    setSection(next);
    requestAnimationFrame(() => document.getElementById(`kb-section-${next}`)?.focus({ preventScroll: true }));
  }
  // LF-082: "Lewati" keeps answers already typed (changed) instead of dropping them, and
  // never blocks: hours are kept only while the field holds a valid value (HoursField does
  // not report a cleared field, so an invalid/cleared field = the hours already saved).
  const otherDirty = desc !== String(tenant?.agent_config?.description || '')
    || services !== String(kbSaved.services ?? '')
    || booking !== (BOOKING_MODES.includes(kbSaved.booking_mode as BookingMode) ? kbSaved.booking_mode : 'capture');

  async function handleSkip() {
    const keepHours = hoursValidityRef.current.valid && hours !== savedHours;
    if (keepHours || otherDirty) { await persistKbBasic(keepHours ? hours : savedHours); return; }
    // Skip without answers: kb_basic stays absent (a previously saved kb_basic is kept;
    // uploaded documents live in rag_documents and are untouched).
    if (!tenant?.id) { onNext?.(); return; }
    setSavingBasic(true);
    setErrBasic('');
    try {
      const supabase = getSupabase();
      const { data: fresh, error: fetchErr } = await supabase.from('tenants').select('*').eq('id', tenant.id).single();
      if (fetchErr) throw fetchErr;
      if (!fresh) throw new Error(t.onboarding.nav.tenantNotFound);
      const merged: Record<string, unknown> = { ...(fresh.agent_config || {}), onboarding_step: 3 };
      const { error: updErr } = await supabase
        .from('tenants')
        .update({ agent_config: merged, updated_at: new Date().toISOString() })
        .eq('id', tenant.id);
      if (updErr) throw updErr;
      onNext?.();
    } catch (e: unknown) {
      saveError(e);
    } finally {
      setSavingBasic(false);
    }
  }

  // --- upload section ---
  // Satu sumber per unggahan (aturan API) → tab; hanya input sumber aktif yang tampil & dikirim.
  const [src, setSrc] = useState<'file' | 'url' | 'paste'>('file');
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState('');
  const [paste, setPaste] = useState('');
  const [title, setTitle] = useState('');
  const [uploading, setUploading] = useState(false);
  // ONB-L1: dua fase loading yang jujur — 'uploading' = byte terkirim (%, ANGKA
  // NYATA dari browser via XHR onprogress); 'processing' = server mengekstrak &
  // mengindeks (durasi tak terukur → bar indeterminate + teks tahap, tanpa persen).
  const [phase, setPhase] = useState<'idle' | 'uploading' | 'processing'>('idle');
  const [uploadPct, setUploadPct] = useState(0);
  const [errUpload, setErrUpload] = useState('');
  const [docs, setDocs] = useState<RagDoc[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [errDocs, setErrDocs] = useState('');

  async function fetchDocs() {
    setLoadingDocs(true);
    setErrDocs('');
    try {
      const supabase = getSupabase();
      const { data } = await supabase.auth.getSession();
      const token = data.session?.access_token;
      const base = getApiBase();
      const fetchUrl = `${base}/api/knowledge/documents`;
      const r = await fetch(fetchUrl, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
      if (!r.ok) {
        const body = await r.text().catch(() => '');
        throw new Error(body || `HTTP ${r.status}`);
      }
      const j = await r.json();
      setDocs(j.documents || []);
    } catch (e: any) {
      // LR-21: kegagalan list tidak boleh diam — tampilkan state error (docs/16 §9)
      setErrDocs(e?.message || tk.errList);
      // eslint-disable-next-line no-console
      console.error('[step-knowledge] list docs', e);
    } finally {
      setLoadingDocs(false);
    }
  }

  useEffect(() => { fetchDocs(); }, []);

  // ONB-L1: XHR (bukan fetch) agar onprogress memberi % determinate saat kirim.
  // Setelah byte 100% terkirim, respons menunggu proses server (ekstrak→chunk→
  // embed) — fase itu tak terukur, ditandai 'processing'.
  function xhrUpload(form: FormData, token: string | null, base: string): Promise<{ status: number; json: any; text: string }> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `${base}/api/knowledge/upload`);
      if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          const pct = Math.round((e.loaded / e.total) * 100);
          setUploadPct(pct);
          if (pct >= 100) setPhase('processing');
        }
      };
      xhr.onload = () => {
        let json: any = null;
        try { json = JSON.parse(xhr.responseText); } catch { /* body non-JSON */ }
        resolve({ status: xhr.status, json, text: xhr.responseText || '' });
      };
      xhr.onerror = () => reject(new Error('network unreachable'));
      xhr.send(form);
    });
  }

  async function handleUpload() {
    setErrUpload('');
    const hasFile = src === 'file' && !!file;
    const hasUrl = src === 'url' && url.trim().length > 0;
    const hasPaste = src === 'paste' && paste.trim().length > 0;
    if (!hasFile && !hasUrl && !hasPaste) { setErrUpload(tk.errNone); return; }
    if (hasFile && file.size > MAX_BYTES) { setErrUpload(tk.errFileTooLarge); return; }
    if (hasPaste && new Blob([paste]).size > MAX_BYTES) { setErrUpload(tk.errPasteTooLarge); return; }
    setUploading(true);
    setUploadPct(0);
    setPhase('uploading');
    try {
      const supabase = getSupabase();
      const { data } = await supabase.auth.getSession();
      const token = data.session?.access_token;
      const base = getApiBase();
      const form = new FormData();
      if (hasFile) form.append('file', file);
      if (hasUrl) form.append('url', url.trim());
      if (hasPaste) form.append('paste', paste.trim());
      if (title.trim()) form.append('title', title.trim());
      const r = await xhrUpload(form, token ?? null, base);
      if (r.status < 200 || r.status >= 300) {
        let msg = `HTTP ${r.status}`;
        const j = r.json;
        // ONB-R2: detail terstruktur (kb_unreadable) → pesan terlokali, bukan "[object Object]"
        if (j?.detail && typeof j.detail === 'object') {
          msg = j.detail.code === 'kb_unreadable' ? tk.errUnreadable : (j.detail.message || JSON.stringify(j.detail));
        } else {
          msg = j?.detail || j?.message || (r.text ? r.text.slice(0, 300) : msg);
        }
        throw new Error(msg);
      }
      // success: reset inputs, refresh list
      setFile(null);
      // reset file input value via DOM
      const el = document.getElementById('kb-file-input') as HTMLInputElement | null;
      if (el) el.value = '';
      setUrl('');
      setPaste('');
      setTitle('');
      await fetchDocs();
    } catch (e: any) {
      setErrUpload(e.message || String(e));
    } finally {
      setUploading(false);
      setPhase('idle');
      setUploadPct(0);
    }
  }

  async function handleDelete(id: string) {
    setErrUpload('');
    try {
      const supabase = getSupabase();
      const { data } = await supabase.auth.getSession();
      const token = data.session?.access_token;
      const base = getApiBase();
      const r = await fetch(`${base}/api/knowledge/documents/${id}`, {
        method: 'DELETE',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!r.ok) {
        const body = await r.text().catch(() => '');
        throw new Error(body || `HTTP ${r.status}`);
      }
      setDocs((prev) => prev.filter((d) => d.id !== id));
    } catch (e: any) {
      setErrUpload(e.message || String(e));
    }
  }

  return (
    <div data-testid="wizard-step-knowledge" className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 px-6 pb-7 sm:px-8 sm:pb-8">
        <nav aria-label={tk.sections.label} className="mb-6 grid grid-cols-2 gap-2 min-[380px]:grid-cols-4">
          {[
            { label: tk.sections.hours, Icon: Clock3 },
            { label: tk.sections.services, Icon: BriefcaseBusiness },
            { label: tk.sections.booking, Icon: CalendarCheck },
            { label: tk.sections.documents, Icon: FileText },
          ].map(({ label, Icon }, index) => (
            <button key={label} type="button" onClick={() => goToSection(index)} aria-current={section === index ? 'step' : undefined}
              className={`flex min-h-[64px] min-w-0 flex-col items-center justify-center gap-1.5 rounded-xl border px-1.5 py-2 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 sm:min-h-[60px] sm:flex-row sm:gap-2 sm:px-3 sm:text-sm ${section === index ? 'border-primary bg-primary/10 text-primary shadow-sm' : 'border-border bg-card text-muted-foreground hover:border-primary/40 hover:bg-muted/50 hover:text-foreground'}`}>
              <Icon aria-hidden="true" className="h-4 w-4 shrink-0" strokeWidth={1.8} />
              <span className="text-center leading-tight">{label}</span>
            </button>
          ))}
        </nav>
        {/* Info dasar terpandu: Jam → Layanan → Pemesanan, + contoh jawaban live */}
        <div className="min-w-0">
          <div id="kb-section-0" tabIndex={-1} hidden={section !== 0} className="space-y-3 focus:outline-none">
            <h3 className="font-medium text-sm">{tk.guideHoursTitle}</h3>
            <HoursField ref={hoursRef} key={savedHours} id="kb-hours" label={tk.hoursLabel} value={hours} onChange={setHours} defaultZone={String(tenant?.agent_config?.zone || '')} onValidityChange={(v) => { hoursValidityRef.current = v; }} />
          </div>
          <div id="kb-section-1" tabIndex={-1} hidden={section !== 1} className="space-y-2 focus:outline-none">
            <h3 className="font-medium text-sm">{tk.guideServicesTitle}</h3>
            <p className="text-xs text-muted-foreground">{tk.guideServicesNote}</p>
            <div className="flex flex-wrap gap-2" role="group" aria-label={tk.guideServicesTitle}>
              {serviceOptions.map((label) => (
                <button
                  key={label}
                  type="button"
                  data-testid={`kb-service-${label}`}
                  aria-pressed={pickedServices.includes(label)}
                  onClick={() => toggleService(label)}
                  className={`flex min-h-[44px] items-center gap-2 rounded-lg border px-3 text-sm ${pickedServices.includes(label) ? 'border-primary bg-primary/10 text-primary' : 'border-input'}`}
                >
                  <span aria-hidden className={`flex h-5 w-5 items-center justify-center rounded-full border text-xs ${pickedServices.includes(label) ? 'border-primary bg-primary text-primary-foreground' : 'border-input text-transparent'}`}>✓</span>
                  {serviceLabel(label)}
                </button>
              ))}
            </div>
            <div className="rounded-xl border bg-muted/40 p-3 text-sm leading-relaxed" role="status">
              <p className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{tk.guideServicesAnswer}</p>
              <p data-testid="kb-services-answer">{pickedServices.length || servicesExtra.trim() ? tk.servicesAnswer.replace('{services}', [...pickedServices.map(serviceLabel), ...servicesExtra.split(',').map((s) => s.trim()).filter(Boolean)].join(', ')) : tk.servicesEmpty}</p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="kb-services">{tk.servicesExtraLabel} <span className="font-normal text-muted-foreground">({tk.optional})</span></Label>
              <Textarea id="kb-services" data-testid="kb-services" placeholder={tk.servicesPlaceholder} value={servicesExtra} onChange={(e) => changeExtra(e.target.value)} rows={2} />
            </div>
          </div>
          <div id="kb-section-2" tabIndex={-1} hidden={section !== 2} className="space-y-2 focus:outline-none">
            <h3 className="font-medium text-sm">{tk.guideBookingTitle}</h3>
            <div className="grid gap-2" role="group" aria-label={tk.guideBookingTitle}>
              {BOOKING_MODES.map((m) => (
                <button
                  key={m}
                  type="button"
                  data-testid={`kb-booking-${m}`}
                  aria-pressed={booking === m}
                  onClick={() => setBooking(m)}
                  className={`rounded-lg border p-3 text-left ${booking === m ? 'border-primary bg-primary/5' : 'border-input'}`}
                >
                  <span className="flex items-center gap-2 text-sm font-semibold">
                    <span aria-hidden className={`flex h-5 w-5 items-center justify-center rounded-full border text-xs ${booking === m ? 'border-primary bg-primary text-primary-foreground' : 'border-input text-transparent'}`}>✓</span>
                    {tk.bookingModes[m].label}
                  </span>
                  <span className="mt-0.5 block text-xs text-muted-foreground">{tk.bookingModes[m].desc}</span>
                </button>
              ))}
            </div>
            <div className="rounded-xl border bg-muted/40 p-3 text-sm leading-relaxed" role="status">
              <p className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{tk.guideBookingAnswer}</p>
              <p data-testid="kb-booking-answer">{tk.bookingAnswers[booking]}</p>
            </div>
          </div>
          <div hidden={section !== 2} className="mt-4 space-y-2">
            <Label htmlFor="kb-desc">{tk.descLabel} <span className="font-normal text-muted-foreground">({tk.optional})</span></Label>
            <Textarea id="kb-desc" data-testid="kb-desc" value={desc} onChange={(e) => setDesc(e.target.value)} rows={2} placeholder={tk.descPlaceholder} />
            <p className="text-xs text-muted-foreground">{tk.descHint}</p>
          </div>
          {errBasic && <p className="text-sm text-destructive">{errBasic}</p>}
        </div>

      {/* Dokumen opsional; isian tetap terpasang saat berpindah bagian. */}
      <div id="kb-section-3" tabIndex={-1} hidden={section !== 3} className="space-y-3 min-w-0 focus:outline-none">
        <h3 className="font-medium text-sm">{tk.docsTitle}</h3>
        <p className="text-xs text-muted-foreground">{tk.docsHint}</p>

        {/* forceMount + hidden: isian tab lain tetap tersimpan saat berpindah tab. */}
        <Tabs value={src} onValueChange={(v) => { setSrc(v as typeof src); setErrUpload(''); }}>
          <TabsList className="grid w-full grid-cols-3">
            <TabsTrigger value="file" data-testid="kb-src-file">{tk.fileLabel}</TabsTrigger>
            <TabsTrigger value="url" data-testid="kb-src-url">{tk.urlLabel}</TabsTrigger>
            <TabsTrigger value="paste" data-testid="kb-src-paste">{tk.pasteLabel}</TabsTrigger>
          </TabsList>
          <TabsContent value="file" forceMount className="data-[state=inactive]:hidden">
            <Input id="kb-file-input" data-testid="kb-file-input" aria-label={tk.fileLabel} type="file" accept=".pdf,.docx,.txt,.md,.html" onChange={(e) => {
              const f = e.target.files?.[0] || null;
              if (f && f.size > MAX_BYTES) { setErrUpload(tk.errFileTooLarge); e.target.value=''; setFile(null); return; }
              setErrUpload('');
              setFile(f);
            }} />
          </TabsContent>
          <TabsContent value="url" forceMount className="data-[state=inactive]:hidden">
            <Input id="kb-url-input" data-testid="kb-url-input" aria-label={tk.urlLabel} placeholder="https://..." value={url} onChange={(e) => setUrl(e.target.value)} />
          </TabsContent>
          <TabsContent value="paste" forceMount className="data-[state=inactive]:hidden">
            <Textarea id="kb-paste-input" data-testid="kb-paste-input" aria-label={tk.pasteLabel} placeholder={tk.pastePlaceholder} value={paste} onChange={(e) => setPaste(e.target.value)} rows={3} />
          </TabsContent>
        </Tabs>

        <details className="group text-sm">
          <summary className="min-h-11 cursor-pointer content-center text-muted-foreground hover:text-foreground">{tk.titleLabel}</summary>
          <div className="pb-1">
            <Label htmlFor="kb-title-input" className="sr-only">{tk.titleLabel}</Label>
            <Input id="kb-title-input" data-testid="kb-title-input" placeholder={tk.titlePlaceholder} value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
        </details>

        {errUpload && <p className="text-sm text-destructive" role="alert" data-testid="kb-upload-error">{errUpload}</p>}

        <Button type="button" data-testid="kb-upload-btn" onClick={handleUpload} loading={uploading} className="min-h-[44px]">
          {uploading ? tk.uploading : tk.upload}
        </Button>

        {/* ONB-L1: dua fase loading yang jujur — % determinate saat kirim byte,
            indeterminate + teks tahap saat server memproses (docs/16: jujur). */}
        {phase !== 'idle' && (
          <div className="space-y-1.5" data-testid="kb-upload-progress">
            <Progress value={phase === 'uploading' ? uploadPct : null} ariaLabel={tk.uploading} />
            <p className="text-xs text-muted-foreground" aria-live="polite">
              {phase === 'uploading' ? `${tk.uploading} ${uploadPct}%` : tk.processing}
            </p>
          </div>
        )}

        {/* List */}
        <div className="pt-2">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium">{tk.listTitle}</span>
            <Button type="button" variant="ghost" size="sm" onClick={fetchDocs} disabled={loadingDocs} className="min-h-[44px]">{loadingDocs ? t.common.state.loading : tk.refresh}</Button>
          </div>
          <div data-testid="kb-doc-list" className="mt-2 space-y-2">
            {errDocs && <p className="text-xs text-destructive" role="alert" data-testid="kb-doc-error">{errDocs}</p>}
            {docs.length === 0 && !errDocs && <p className="text-xs text-muted-foreground">{loadingDocs ? t.common.state.loading : tk.empty}</p>}
            {docs.map((d) => (
              <div key={d.id} data-testid={`kb-doc-${d.id}`} className="flex items-center justify-between gap-3 border-b py-2 text-sm">
                <div className="flex flex-col gap-0.5 min-w-0">
                  <span className="font-medium truncate">{d.title}</span>
                  {d.status && <span className="text-xs text-muted-foreground">{d.status}</span>}
                </div>
                <Button type="button" variant="ghost" size="sm" className="min-h-[44px] shrink-0 text-destructive hover:text-destructive" aria-label={`${t.common.actions.delete}: ${d.title}`} data-testid={`kb-delete-${d.id}`} onClick={() => handleDelete(d.id)}>{t.common.actions.delete}</Button>
              </div>
            ))}
          </div>
        </div>
      </div>
      </div>
      <WizardNav
        onBack={section === 0 ? onBack : () => goToSection(section - 1)}
        nextLabel={section === 3 ? t.onboarding.nav.saveNext : t.common.actions.next}
        onNext={section === 3 ? handleSave : () => goToSection(section + 1)}
        loading={savingBasic}
        loadingLabel={t.common.actions.saving}
        nextTestId="kb-save"
        tertiary={{ label: tk.skip, onClick: handleSkip, disabled: savingBasic, testId: 'kb-skip' }}
      />
    </div>
  );
}
