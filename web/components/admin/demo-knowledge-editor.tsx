'use client';
import { useEffect, useRef, useState } from 'react';
import { BookOpen, AlertTriangle, FileText, History, Plus, Trash2, RotateCcw, ChevronDown, ChevronUp, Wrench } from 'lucide-react';
import { Card, CardContent } from '@/components/ui/card';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Checkbox } from '@/components/ui/checkbox';
import { parse, stringify, Scalar } from 'yaml';
import { apiFetch, ApiError } from '@/lib/api';

type SectionMeta = { name: string; always_on: boolean };

const INTENTS = ['default', 'price', 'booking', 'policy', 'support', 'info'] as const;

// NAT-06 default exemplars — alur tool call eksplisit (sinkron dengan templates.py)
// BT-05: taksonomi vertical = use case halaman marketing /use-case (+ sales_meeting
// kompatibilitas). Urutan mengikuti halaman use-case; voice_now (vertical sales
// demo Voice Now, DP-06) sengaja dipertama dan jadi default.
const VERTICAL_OPTIONS = [
  { id: 'voice_now', label: 'Voice Now — Sales' },
  { id: 'villa', label: 'Hotel / Villa / Homestay' },
  { id: 'restaurant', label: 'Restoran & Kafe' },
  { id: 'clinic', label: 'Klinik & Spa' },
  { id: 'retail', label: 'Retail & Toko' },
  { id: 'properti', label: 'Properti & Agen' },
  { id: 'logistik', label: 'Logistik & Kurir' },
  { id: 'sales_meeting', label: 'Sales Meeting' },
] as const;

const VERTICAL_LABEL: Record<string, string> = Object.fromEntries(
  VERTICAL_OPTIONS.map((v) => [v.id, v.label]),
);

// A profile outage must never turn Voice Now into a villa catalog.
const FALLBACK_OFFERING_FIELDS = [
  { key: 'name', label: 'Nama layanan', type: 'str', required: true },
  { key: 'desc', label: 'Keterangan', type: 'str' },
];
const DEFAULT_EXEMPLAR_ID = `Pengunjung: "Apakah Voice Now cocok untuk bisnis saya?"
Agen: "Boleh cerita jenis bisnis dan pertanyaan pelanggan yang paling sering masuk?"
Pengunjung: "Ada promo?"
[tool: search_business_info(query="promo Voice Now terbaru")]
Agen: "Saya cek promo yang berlaku dulu, lalu kita lihat syaratnya bersama."`;
const DEFAULT_EXEMPLAR_EN = `Visitor: "Would Voice Now fit my business?"
Agent: "What kind of business do you run, and what do callers usually ask?"
Visitor: "Are there any promotions?"
[tool: search_business_info(query="current Voice Now promotion")]
Agent: "Let me check the current promotion and its conditions."`;

export type DemoPreviewConfig = {
  persona?: { id?: string; en?: string };
  greeting?: Record<string, unknown>;
  tts?: { persona_id?: string };
};
type KnowledgeSnapshot = { yaml: string; dirty: boolean; ready: boolean };
type EditorProps = {
  embedded?: boolean;
  demoConfig?: DemoPreviewConfig;
  onKnowledgeChange?: (snapshot: KnowledgeSnapshot) => void;
};

// UI-A10: tidak ada estimasi biaya/token di UI — angka vendor lama dihapus,
// bukan dipindah. Biaya nyata ikut paket aktif (seed.sql), bukan formula kata.

// Jam 24-jam (HH:MM) yang bisa diketik: "07:38" sah, "7:38" dinormalisasi
// jadi "07:38". Kosong, jam 24+/menit 60+ → pesan error field, nilai tak ditulis.
function validateTime24(raw: string): { ok: true; value: string } | { ok: false; error: string } {
  const t = raw.trim();
  if (!t) return { ok: false, error: 'Jam wajib diisi (HH:MM, mis. 07:38).' };
  const m = /^(\d{1,2}):(\d{1,2})$/.exec(t);
  if (!m) return { ok: false, error: 'Format jam HH:MM, mis. 07:38.' };
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 23) return { ok: false, error: 'Jam 00–23.' };
  if (min > 59) return { ok: false, error: 'Menit 00–59.' };
  return { ok: true, value: `${String(h).padStart(2, '0')}:${String(min).padStart(2, '0')}` };
}

export default function DemoKnowledgeEditor({ embedded = false, demoConfig, onKnowledgeChange }: EditorProps) {
  const [km, setKm] = useState('');
  const [savedKm, setSavedKm] = useState('');
  const [saving, setSaving] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewLocale, setPreviewLocale] = useState<'id' | 'en'>('id');
  const [previewContext, setPreviewContext] = useState('hero');
  const [previewRetry, setPreviewRetry] = useState(0);
  const dirty = km !== savedKm;
  const previewConfigKey = JSON.stringify(demoConfig);
  const [sections, setSections] = useState<SectionMeta[]>([]);
  const [versions, setVersions] = useState<number[]>([]);
  const [intent, setIntent] = useState<string>('default');
  const [preview, setPreview] = useState<{ text: string; sections: string[]; chars: number } | null>(null);
  const [pvError, setPvError] = useState('');
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [error, setError] = useState('');
  const [liveError, setLiveError] = useState('');
  const [tab, setTab] = useState('form');
  const [step, setStep] = useState(0);
  const [vertical, setVertical] = useState('voice_now');
  const [profile, setProfile] = useState<any>(null);
  const [profileLoading, setProfileLoading] = useState(false);
  const seq = useRef(0);
  const [techOpen, setTechOpen] = useState(false);
  // UI-A10: error per-field untuk jam (key = policy field), draft tetap di editor.
  const [timeErrors, setTimeErrors] = useState<Record<string, string>>({});

  const loadKnowledge = () => {
    setLoading(true);
    setLoadFailed(false);
    setError('');
    apiFetch<{ knowledge_yaml: string; sections: SectionMeta[]; versions: number[] }>('/api/knowledge')
      .then((d) => {
        setKm(d.knowledge_yaml || '');
        setSavedKm(d.knowledge_yaml || '');
        setSections(d.sections || []);
        setVersions(d.versions || []);
        // BT-05: vertical aktif diambil dari YAML (identity.vertical) — satu
        // sumber kebenaran, ikut tersimpan saat Simpan.
        try {
          const v = parse(d.knowledge_yaml || '')?.identity?.vertical;
          if (typeof v === 'string' && VERTICAL_OPTIONS.some((o) => o.id === v)) setVertical(v);
        } catch { /* YAML rusak — biarkan default voice_now */ }
        setLoadFailed(false);
        setLoading(false);
      })
      .catch((e) => {
        setKm('');
        setLoadFailed(true);
        setError(e instanceof ApiError && (e.status === 401 || e.status === 403) ? 'Khusus admin — masuk dengan akun admin untuk mengedit.' : 'Basis pengetahuan belum dapat dimuat. Periksa koneksi lalu coba lagi.');
        setLoading(false);
      });
  };

  useEffect(() => {
    loadKnowledge();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    onKnowledgeChange?.({ yaml: km, dirty, ready: !loading && !loadFailed && !!km });
  }, [km, dirty, loading, loadFailed, onKnowledgeChange]);

  useEffect(() => {
    if (!dirty || embedded) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    const navigate = (event: MouseEvent) => {
      const link = (event.target as Element)?.closest('a[href]') as HTMLAnchorElement | null;
      if (event.defaultPrevented || !link || link.target === '_blank' || link.href === window.location.href) return;
      if (!window.confirm('Basis pengetahuan belum disimpan. Tinggalkan perubahan?')) {
        event.preventDefault(); event.stopPropagation();
      }
    };
    window.addEventListener('beforeunload', warn);
    document.addEventListener('click', navigate, true);
    return () => {
      window.removeEventListener('beforeunload', warn);
      document.removeEventListener('click', navigate, true);
    };
  }, [dirty, embedded]);

  useEffect(() => {
    let cancelled = false;
    setProfile(null);
    setProfileLoading(true);
    apiFetch<any>(`/api/profiles/${vertical}`)
      .then((d) => { if (!cancelled) setProfile(d); })
      .catch(() => { if (!cancelled) setProfile(null); })
      .finally(() => { if (!cancelled) setProfileLoading(false); });
    return () => { cancelled = true; };
  }, [vertical]);

  // Live preview debounce 500ms on [km,intent]
  useEffect(() => {
    if (loading || loadFailed || !km) return;
    const id = ++seq.current;
    setPreview(null); setPvError(''); setPreviewBusy(true);
    const t = setTimeout(async () => {
      try {
        const b = await apiFetch<{ system_prompt: string; sections: string[]; chars: number; detail?: string }>('/api/knowledge/preview', {
          method: 'POST',
          body: JSON.stringify({ knowledge_yaml: km, intent, demo: { locale: previewLocale, context: previewContext, ...(demoConfig ? { config: demoConfig } : {}) } }),
        });
        if (seq.current !== id) return;
        setPreview({ text: b.system_prompt, sections: b.sections || [], chars: b.chars });
        setPvError('');
        setLiveError('');
      } catch (e: any) {
        if (seq.current === id) {
          const msg = e.message || String(e);
          const indo = demoConfig && /persona|voice/i.test(msg) ? 'Periksa basis pengetahuan demo pada tab Basis Pengetahuan sebelum memuat pratinjau.'
            : msg.includes('missing top-level keys') ? 'YAML tidak lengkap: ' + msg
            : msg.includes('identity missing') ? 'Identitas belum lengkap: ' + msg
            : msg.includes('unknown intent') ? 'Intent tidak dikenal'
            : msg;
          setPvError(indo);
        }
      } finally {
        if (seq.current === id) setPreviewBusy(false);
      }
    }, 500);
    return () => { clearTimeout(t); ++seq.current; };
  }, [km, intent, loading, loadFailed, previewLocale, previewContext, previewConfigKey, previewRetry]);

  // parse current yaml to object
  const parsed = (() => {
    try {
      const obj = parse(km);
      return obj as any;
    } catch {
      return null;
    }
  })();
  const identity = parsed?.identity || {};
  const offerings = Array.isArray(parsed?.offerings) ? parsed.offerings : [];
  const policies = parsed?.policies || {};
  const faq = Array.isArray(parsed?.faq) ? parsed.faq : [];
  const exemplars = parsed?.exemplars || {};
  const parseError = (() => {
    try { parse(km); return ''; } catch (e:any) { return e.message; }
  })();

  const rawPf = profile?.prompt_layer?.policies_fields;
  const policyFields: {key:string; label:string; type:string; required?:boolean; options?:any[]; writable?:boolean }[] =
    vertical === 'voice_now'
      ? [
          { key: 'business_hours', label: 'Jam layanan', type: 'multiline' },
          { key: 'trial_start', label: 'Trial dimulai', type: 'multiline' },
          { key: 'trial_end', label: 'Setelah trial berakhir', type: 'multiline' },
          { key: 'plan_choice', label: 'Pemilihan paket', type: 'multiline' },
          { key: 'trial_days', label: 'Durasi trial (hari)', type: 'int', writable: false },
          { key: 'trial_minutes', label: 'Kuota trial (menit)', type: 'int', writable: false },
        ]
      : Array.isArray(rawPf) && rawPf.length > 0
      ? rawPf.map((f:any) => ({ type: f.type || 'str', ...f }))
      : Object.keys(policies).filter((key) => ['string', 'number', 'boolean'].includes(typeof policies[key])).map((key) => ({ key, label: key, type: typeof policies[key] === 'boolean' ? 'bool' : typeof policies[key] === 'number' ? 'int' : 'str' }));

  // BT-05: schema field "Layanan & Harga" dari profil vertical (offerings_fields)
  // — dulu hardcoded kapasitas tamu + harga per malam + kolam untuk semua tipe.
  const rawOffF = profile?.offerings_fields;
  const offeringFields: {key:string; label:string; type:string; required?:boolean; options?:any[]}[] =
    Array.isArray(rawOffF) && rawOffF.length > 0
      ? rawOffF.map((f:any) => ({ type: f.type || 'str', ...f }))
      : FALLBACK_OFFERING_FIELDS as any;

  // Ganti tipe bisnis: simpan ke YAML identity.vertical (ikut "Simpan").
  const changeVertical = (v: string) => {
    setVertical(v);
    updateYaml((o) => {
      o.identity = o.identity || {};
      o.identity.vertical = v;
    });
  };

  // helper to update yaml via object mutation
  const updateYaml = (updater: (obj:any)=>void) => {
    try {
      const obj = parse(km) || {};
      updater(obj);
      setKm(stringify(obj));
      setLiveError('');
    } catch (e:any) {
      setLiveError('Gagal memperbarui: ' + e.message);
    }
  };

  const save = async () => {
    if (loadFailed || loading) {
      setStatus('');
      setError('Belum bisa menyimpan — knowledge belum berhasil dimuat. Tekan Coba lagi.');
      return;
    }
    const badKeys = Object.keys(timeErrors);
    if (badKeys.length > 0) {
      const first = badKeys[0];
      setStatus('');
      setError(`Jam tidak valid (${timeErrors[first]}) — perbaiki dulu sebelum menyimpan.`);
      document.getElementById(`pol_${first}`)?.focus();
      return;
    }
    try { parse(km); } catch (e:any) {
      setStatus('');
      setError('YAML tidak valid: ' + e.message + ' — periksa tab Lanjutan');
      return;
    }
    if (saving) return;
    const submitted = km;
    setSaving(true);
    setStatus('Menyimpan...');
    setError('');
    try {
      const b = await apiFetch<{ version: number; detail?: string }>('/api/knowledge', {
        method: 'PUT',
        body: JSON.stringify({ knowledge_yaml: submitted }),
      });
      setSavedKm(submitted);
      setStatus(`Basis pengetahuan tersimpan (v${b.version})`);
      setVersions((v) => [...v, b.version].sort((a, z) => a - z));
    } catch (e: any) {
      let msg = e.message || String(e);
      if (msg.includes('403') || msg.includes('admin required')) msg = 'Khusus admin — login dengan akun admin.';
      else if (msg.includes('missing top-level')) msg = 'YAML belum lengkap — pastikan identity, offerings, policies, faq ada';
      else if (msg.includes('identity missing')) msg = 'Identitas belum lengkap — isi nama bisnis';
      else if (msg.includes('identity.language')) msg = 'Bahasa harus salah satu: id, en, atau auto';
      else if (msg.includes('verbosity')) msg = 'Tingkat keramahan harus: ringkas, seimbang, atau hangat';
      else if (!msg.startsWith('YAML')) msg = 'Gagal menyimpan: ' + msg;
      setStatus('');
      setError(msg + ' Draft Anda tetap ada; perbaiki masalah lalu simpan lagi.');
    } finally {
      setSaving(false);
    }
  };

  const restore = async (n: number) => {
    if (dirty && !window.confirm(`Ganti draft yang belum disimpan dengan versi ${n}?`)) return;
    setRestoring(true);
    setError('');
    try {
      const b = await apiFetch<{ knowledge_yaml: string; detail?: string }>(`/api/knowledge/versions/${n}`);
      // UI-A10: versi lama hanya mengisi EDITOR sebagai draft — tidak menyentuh
      // live path; Simpan selalu menulis versi baru (max+1 di server).
      setKm(b.knowledge_yaml);
      try { setVertical(parse(b.knowledge_yaml)?.identity?.vertical || 'voice_now'); } catch {}
      setTimeErrors({});
      setStatus(`Memuat v${n} — tekan Simpan untuk menulis v${(versions.at(-1) ?? 0) + 1}`);
    } catch (e: any) {
      setError('Versi belum dapat dimuat. Draft tetap ada; coba lagi. ' + e.message);
    } finally { setRestoring(false); }
  };

  if (loading) return <div className="text-muted-foreground">Memuat...</div>;
  if (loadFailed) {
    return (
      <div data-testid="demo-knowledge-editor" className="space-y-5 text-[13px] min-w-0 [&_input]:min-h-11 [&_textarea]:text-base [&_button]:min-h-11 [&_input]:text-base sm:[&_textarea]:text-sm sm:[&_input]:text-sm">
        <div className="flex items-center gap-2">
          <BookOpen size={18} className="text-primary" />
          <h2 className="text-xl font-semibold tracking-tight">Basis Pengetahuan Demo</h2>
        </div>
        <div className="bg-warning-soft border border-warning/30 rounded p-3 text-sm text-warning flex items-center gap-2" role="alert">
          <AlertTriangle size={16} /> {error || 'Gagal memuat knowledge.'}
        </div>
        <p className="text-sm text-muted-foreground">Editor dikunci sampai data berhasil dimuat — supaya draft contoh tidak menimpa data live.</p>
        <button onClick={loadKnowledge} className="px-4 py-2 rounded-xl bg-brand text-white text-[13px] font-medium hover:bg-brand-strong shadow-sm">
          Coba lagi
        </button>
      </div>
    );
  }
  const showErrorBanner = error && km;

  const active = new Set(preview?.sections ?? []);

  return (
    <div data-testid="demo-knowledge-editor" className="space-y-5 text-[13px] min-w-0 [&_input]:min-h-11 [&_textarea]:text-base [&_button]:min-h-11 [&_input]:text-base sm:[&_textarea]:text-sm sm:[&_input]:text-sm">
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <BookOpen size={18} className="text-primary" />
          <h2 className="text-xl font-semibold tracking-tight">Basis Pengetahuan Demo</h2>
          {km.length > 0 && <span className="text-[11px] bg-secondary border border-border rounded px-2 py-0.5 ml-2 hidden sm:inline">{km.length} karakter</span>}
        </div>
        <p className="text-[13px] text-muted-foreground">Informasi Voice Now untuk demo publik. Bisnis pelanggan memakai basis pengetahuan mereka sendiri.</p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card p-3">
        <p data-testid="kb-dirty" role="status" className="text-sm text-muted-foreground">{dirty ? 'Basis pengetahuan memiliki draft belum disimpan.' : 'Basis pengetahuan sesuai versi tersimpan.'}</p>
        <button data-testid="kb-save" disabled={saving || !dirty || !!parseError || Object.keys(timeErrors).length > 0} onClick={save} className="rounded-lg bg-brand px-4 py-2 font-medium text-white hover:bg-brand-strong disabled:opacity-50">{saving ? 'Menyimpan…' : 'Simpan basis pengetahuan'}</button>
      </div>
      <p className="text-xs text-muted-foreground">Simpan di sini hanya mengubah basis pengetahuan; perilaku dan suara disimpan terpisah.</p>
      {showErrorBanner && (
        <div className="bg-warning-soft border border-warning/30 rounded p-3 text-sm text-warning flex items-center gap-2">
          <AlertTriangle size={16} /> {error}
        </div>
      )}
      {liveError && (
        <div className="bg-destructive/10 border border-destructive/30 rounded p-2 text-sm text-destructive">{liveError}</div>
      )}
      {parseError && (
        <div className="bg-destructive/10 border border-destructive/30 rounded p-2 text-sm text-destructive flex gap-2">
          <AlertTriangle size={14} className="mt-0.5" /> YAML tidak valid: {parseError}
        </div>
      )}

      <Tabs value={tab} onValueChange={setTab} className="w-full">
        <TabsList>
          <TabsTrigger value="form">Formulir</TabsTrigger>
          <TabsTrigger value="advanced">Lanjutan (YAML)</TabsTrigger>
        </TabsList>

        <TabsContent value="form" className="space-y-6">
          {/* Wizard stepper */}
          <div className="flex items-center gap-2 p-3 rounded-xl border bg-card shadow-sm">
            {[
              { n: 0, label: 'Profil Usaha' },
              { n: 1, label: 'Layanan & Harga' },
              { n: 2, label: 'Aturan & FAQ' },
            ].map((s, idx) => (
              <div key={s.n} className="flex items-center gap-2 flex-1">
                <button
                  data-testid={`kb-step-${s.n}`} aria-label={s.label} aria-current={step === s.n ? 'step' : undefined} onClick={() => setStep(s.n)}
                  className={`w-8 h-8 rounded-full grid place-items-center text-sm font-bold border-2 transition-colors ${step === s.n ? 'bg-primary text-primary-foreground border-primary' : step > s.n ? 'bg-primary/20 text-primary border-primary/30' : 'bg-secondary text-muted-foreground border-border'}`}
                >
                  {step > s.n ? '✓' : s.n + 1}
                </button>
                <span className={`text-sm font-medium hidden sm:inline ${step === s.n ? 'text-foreground' : 'text-muted-foreground'}`}>{s.label}</span>
                {idx < 2 && <div className={`flex-1 h-0.5 mx-1 ${step > s.n ? 'bg-primary/40' : 'bg-border'}`} />}
              </div>
            ))}
          </div>
          <div className="flex items-center justify-between">
            <p className="text-sm text-muted-foreground">
              {step === 0 && 'Langkah 1 dari 3 — isi identitas usaha agar agen menyapa dengan benar'}
              {step === 1 && 'Langkah 2 dari 3 — atur layanan dan harga'}
              {step === 2 && 'Langkah 3 dari 3 — atur aturan dan pertanyaan umum'}
            </p>
            <span className="text-xs text-muted-foreground">{step + 1} / 3</span>
          </div>

          {/* Step 0: Identity + Persona */}
          {step === 0 && (
          <Card className="rounded-xl shadow-sm bg-card"><CardContent className="p-4">
            <h2 className="font-semibold mb-3 flex items-center gap-2">Identitas Usaha</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <Label htmlFor="biz_name">Nama Bisnis *</Label>
                <Input id="biz_name" value={identity.name || ''} onChange={(e)=>updateYaml((o)=>{ o.identity = o.identity || {}; o.identity.name = e.target.value; })} placeholder="Voice Now" />
              </div>
              <div className="md:col-span-2">
                <Label htmlFor="product-description">Tentang produk/manfaat</Label>
                <Textarea id="product-description" data-testid="kb-description" rows={4} value={identity.description || ''} onChange={(e) => updateYaml((o) => { o.identity = o.identity || {}; o.identity.description = e.target.value; })} placeholder="Jelaskan manfaat Voice Now dan kebutuhan bisnis yang dilayani." />
                <p className="mt-1 text-xs text-muted-foreground">Tulis kemampuan yang tersedia dan manfaat yang dapat dipastikan. Gunakan FAQ untuk pertanyaan dan keberatan pengunjung.</p>
              </div>
              <div>
                <Label htmlFor="biz_loc">Lokasi</Label>
                <Input id="biz_loc" value={identity.location || ''} onChange={(e)=>updateYaml((o)=>{ o.identity = o.identity || {}; o.identity.location = e.target.value; })} placeholder="Lokasi layanan (opsional)" />
              </div>
              <div>
                <Label htmlFor="agent_name">Nama Agen (persona)</Label>
                <Input id="agent_name" value={identity.agent_name || ''} onChange={(e)=>updateYaml((o)=>{ o.identity = o.identity || {}; if(e.target.value) o.identity.agent_name = e.target.value; else delete o.identity.agent_name; })} placeholder="Nama persona demo" />
                <p className="text-xs text-muted-foreground mt-1">Nama untuk konteks pengetahuan; suara dan sapaan diatur pada Perilaku & Suara.</p>
              </div>
              <div>
                <Label>Tipe Bisnis</Label>
                {embedded ? <p className="rounded-lg border bg-secondary px-3 py-2">{VERTICAL_LABEL[vertical] || vertical} · demo publik</p> : <Select value={vertical} onValueChange={changeVertical}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {VERTICAL_OPTIONS.map((v) => (<SelectItem key={v.id} value={v.id}>{v.label}</SelectItem>))}
                  </SelectContent>
                </Select>}
                <p className="text-xs text-muted-foreground mt-1">Bentuk form layanan &amp; kebijakan mengikuti tipe ini. Tersimpan saat Simpan.</p>
              </div>
              <div>
                <Label>Bahasa</Label>
                <Select value={identity.language || 'auto'} onValueChange={(v)=>updateYaml((o)=>{ o.identity = o.identity || {}; o.identity.language = v; })}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="auto">Auto (ikuti bahasa penelepon)</SelectItem>
                    <SelectItem value="id">Indonesia</SelectItem>
                    <SelectItem value="en">English</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground mt-1">Auto mengikuti bahasa penelepon pada setiap giliran percakapan.</p>
              </div>
            </div>
          </CardContent></Card>
          )}

          {/* Step 1: Offerings */}
          {step === 1 && (
          <Card className="rounded-xl shadow-sm bg-card"><CardContent className="p-4">
            <div className="flex justify-between items-center mb-3">
              <h2 className="font-semibold">Layanan &amp; Harga</h2>
              <button onClick={()=>updateYaml((o)=>{ o.offerings = o.offerings || []; const blank:any = { id: 'baru-'+Date.now(), name: '' }; offeringFields.forEach((f)=>{ if(f.key==='name') return; if(f.type==='int') blank[f.key]=null; else if(Array.isArray(f.options)) blank[f.key]=f.options[0]==='none'? null : undefined; else blank[f.key]=''; }); o.offerings.push(blank); })} className="text-sm bg-brand text-white hover:bg-brand-strong px-3 py-1 rounded flex items-center gap-1"><Plus size={14}/>Tambah Layanan</button>
            </div>
            <p className="text-xs text-muted-foreground mb-3">Bidang mengikuti Tipe Bisnis ({VERTICAL_LABEL[vertical] || vertical}) — bidang lain tetap tersedia di YAML.</p>
            {offerings.length===0 && <p className="text-sm text-muted-foreground">Belum ada layanan. Klik Tambah Layanan.</p>}
            <div className="space-y-3">
              {offerings.map((off:any, idx:number)=>(
                <div key={idx} className="border border-border rounded p-3 grid grid-cols-2 md:grid-cols-4 gap-2">
                  <div>
                    <Label>Kode</Label>
                    <Input value={off.id || ''} onChange={(e)=>updateYaml((o)=>{ o.offerings[idx].id = e.target.value; })} placeholder="kode-layanan" />
                  </div>
                  {offeringFields.map((f)=>{
                    const val = off[f.key];
                    const label = f.label + (f.required ? ' *' : '');
                    if (f.type === 'int') {
                      return (
                        <div key={f.key}>
                          <Label>{label}</Label>
                          <Input type="number" value={val ?? ''} onChange={(e)=>updateYaml((o)=>{ o.offerings[idx][f.key] = e.target.value ? parseInt(e.target.value) : null; })} placeholder={f.key} />
                        </div>
                      );
                    }
                    if (Array.isArray(f.options) && f.options.length > 0) {
                      return (
                        <div key={f.key}>
                          <Label>{label}</Label>
                          <Select value={val == null ? 'none' : String(val)} onValueChange={(v)=>updateYaml((o)=>{ o.offerings[idx][f.key] = v==='none' ? null : v; })}>
                            <SelectTrigger><SelectValue /></SelectTrigger>
                            <SelectContent>
                              {f.options.map((opt:any)=><SelectItem key={String(opt)} value={String(opt)}>{String(opt)}</SelectItem>)}
                            </SelectContent>
                          </Select>
                        </div>
                      );
                    }
                    return (
                      <div key={f.key}>
                        <Label>{label}</Label>
                        <Input value={val || ''} onChange={(e)=>updateYaml((o)=>{ o.offerings[idx][f.key] = e.target.value; })} placeholder={f.key} />
                      </div>
                    );
                  })}
                  <div className="flex items-end">
                    <button onClick={()=>updateYaml((o)=>{ o.offerings.splice(idx,1); })} className="p-2 hover:bg-red-900/30 rounded text-destructive"><Trash2 size={16}/></button>
                  </div>
                </div>
              ))}
            </div>
          </CardContent></Card>
          )}

          {/* Step 2: Policies + FAQ */}
          {step === 2 && (
          <>
          <Card className="rounded-xl shadow-sm bg-card"><CardContent className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
              <h2 className="font-semibold">Aturan &amp; Kebijakan</h2>
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">Tipe bisnis:</span>
                <span className="text-xs bg-secondary border border-border rounded px-2 py-0.5 font-medium">{VERTICAL_LABEL[vertical] || vertical}</span>
                {!embedded && <button onClick={()=>setStep(0)} className="text-xs text-primary hover:underline">ubah</button>}
                {profileLoading && <span className="text-xs text-muted-foreground">Memuat…</span>}
              </div>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {policyFields.map((f) => {
                const val = (policies as any)[f.key];
                const isWritable = f.writable !== false;
                if (!isWritable) {
                  return (
                    <div key={f.key} className="md:col-span-1">
                      <Label>{f.label}{f.required ? ' *' : ''}</Label>
                      <div className="text-sm bg-secondary border border-border rounded px-3 py-2 mt-1 text-muted-foreground">{val != null && val !== '' ? String(val) : '—'}</div>
                    </div>
                  );
                }
                if (f.type === 'multiline') {
                  return <div key={f.key} className="md:col-span-3">
                    <Label htmlFor={`pol_${f.key}`}>{f.label}</Label>
                    <Textarea id={`pol_${f.key}`} data-testid={`kb-policy-${f.key}`} rows={3} value={val == null ? '' : String(val)} onChange={(e) => updateYaml((o) => { o.policies = o.policies || {}; o.policies[f.key] = e.target.value; })} />
                  </div>;
                }
                if (f.options && f.options.length > 0) {
                  return (
                    <div key={f.key}>
                      <Label>{f.label}{f.required ? ' *' : ''}</Label>
                      <Select value={val != null ? String(val) : ''} onValueChange={(v)=>updateYaml((o)=>{ o.policies = o.policies || {}; o.policies[f.key] = v; })}>
                        <SelectTrigger><SelectValue placeholder="Pilih" /></SelectTrigger>
                        <SelectContent>
                          {f.options.map((opt:any)=><SelectItem key={String(opt)} value={String(opt)}>{String(opt)}</SelectItem>)}
                        </SelectContent>
                      </Select>
                    </div>
                  );
                }
                if (f.type === 'bool') {
                  return (
                    <div key={f.key} className="flex items-center gap-2">
                      <Checkbox checked={!!val} onCheckedChange={(v)=>updateYaml((o)=>{ o.policies = o.policies || {}; o.policies[f.key] = !!v; })} />
                      <Label>{f.label}</Label>
                    </div>
                  );
                }
                if (f.type === 'int') {
                  return (
                    <div key={f.key}>
                      <Label>{f.label}{f.required ? ' *' : ''}</Label>
                      <Input type="number" value={val ?? ''} onChange={(e)=>updateYaml((o)=>{ o.policies = o.policies || {}; if(e.target.value) o.policies[f.key] = parseInt(e.target.value); else if(f.required) o.policies[f.key] = 0; else delete o.policies[f.key]; })} placeholder={f.key} />
                    </div>
                  );
                }
                // UI-A10: field waktu (checkin/checkout/business_hours/jam*) =
                // teks HH:MM yang bisa diketik (tanpa AM/PM, tanpa dropdown).
                // Invalid → error di field, nilai YAML tak diubah (draft aman).
                if (f.type === 'time' || /checkin|checkout|business_hours|^jam/i.test(f.key)) {
                  const err = timeErrors[f.key];
                  return (
                    <div key={f.key}>
                      <Label htmlFor={`pol_${f.key}`}>{f.label}{f.required ? ' *' : ''}</Label>
                      <Input
                        id={`pol_${f.key}`}
                        inputMode="numeric"
                        placeholder="07:38"
                        defaultValue={val != null ? String(val) : ''}
                        key={`${f.key}:${val != null ? String(val) : ''}`}
                        aria-invalid={!!err}
                        aria-describedby={err ? `pol_${f.key}_err` : undefined}
                        onBlur={(e) => {
                          const r = validateTime24(e.target.value);
                          if (r.ok) {
                            setTimeErrors((m) => { const n = { ...m }; delete n[f.key]; return n; });
                            // Quote paksa: YAML sexagesimal ("22:00" → 1320 di
                            // Python safe_load) merusak jam tanpa nol depan.
                            updateYaml((o) => {
                              o.policies = o.policies || {};
                              const s = new Scalar(r.value);
                              s.type = Scalar.QUOTE_DOUBLE;
                              o.policies[f.key] = s;
                            });
                          } else {
                            setTimeErrors((m) => ({ ...m, [f.key]: r.error }));
                          }
                        }}
                      />
                      <p className="text-xs text-muted-foreground mt-1">Format 24 jam, mis. 07:38 (zona: WIB/WITA/WIT ikut teks).</p>
                      {err && <p id={`pol_${f.key}_err`} role="alert" className="text-xs text-destructive mt-1">{err}</p>}
                    </div>
                  );
                }
                return (
                  <div key={f.key}>
                    <Label>{f.label}{f.required ? ' *' : ''}</Label>
                    <Input value={val || ''} onChange={(e)=>updateYaml((o)=>{ o.policies = o.policies || {}; o.policies[f.key] = e.target.value; })} placeholder={f.key} />
                  </div>
                );
              })}
            </div>
            {vertical === 'voice_now' && <p className="mt-3 text-xs text-muted-foreground">Durasi dan kuota di atas adalah isi basis pengetahuan. Hak trial aktual dan harga mengikuti sistem tagihan; field lain tetap tersedia di YAML.</p>}
            {vertical !== 'voice_now' && !profile && !profileLoading && (
              <p className="text-xs text-muted-foreground mt-2">Skema bidang belum tersedia. Field kebijakan yang ada tetap ditampilkan; gunakan YAML untuk bidang lainnya.</p>
            )}
          </CardContent></Card>

          {/* FAQ */}
          <Card className="rounded-xl shadow-sm bg-card"><CardContent className="p-4">
            <div className="flex justify-between items-center mb-3">
              <h2 className="font-semibold">FAQ</h2>
              <button data-testid="kb-add-faq" onClick={()=>updateYaml((o)=>{ o.faq = o.faq || []; o.faq.push({q:'', a:''}); })} className="text-sm bg-secondary hover:bg-muted px-3 py-1 rounded flex items-center gap-1"><Plus size={14}/>Tambah FAQ</button>
            </div>
            <p className="mb-3 text-xs text-muted-foreground">Tambahkan jawaban tentang manfaat, kemampuan, batas layanan, dan keberatan pengunjung. Promo aktif tetap diperiksa dari sistem tagihan.</p>
            {faq.length===0 && <p className="text-sm text-muted-foreground">Belum ada FAQ.</p>}
            <div className="space-y-3">
              {faq.map((item:any, idx:number)=>(
                <div key={idx} className="border border-border rounded p-3 space-y-2">
                  <div>
                    <Label htmlFor={`faq-q-${idx}`}>Pertanyaan {idx + 1}</Label>
                    <Input id={`faq-q-${idx}`} data-testid={`faq-q-${idx}`} value={item.q || ''} onChange={(e)=>updateYaml((o)=>{ o.faq[idx].q = e.target.value; })} placeholder="Bagaimana memulai trial Voice Now?" />
                  </div>
                  <div>
                    <Label htmlFor={`faq-a-${idx}`}>Jawaban {idx + 1}</Label>
                    <Textarea id={`faq-a-${idx}`} data-testid={`faq-a-${idx}`} value={item.a || ''} onChange={(e:any)=>updateYaml((o)=>{ o.faq[idx].a = e.target.value; })} placeholder="Isi jawaban yang sudah dipastikan." rows={2} />
                  </div>
                  <button onClick={()=>updateYaml((o)=>{ o.faq.splice(idx,1); })} className="text-xs text-destructive hover:underline flex items-center gap-1"><Trash2 size={12}/>Hapus</button>
                </div>
              ))}
            </div>
          </CardContent></Card>
          </>
          )}

          {/* Wizard navigation — one primary action per step */}
          <div className="flex items-center justify-between pt-2">
            <button
              onClick={() => setStep(Math.max(0, step - 1))}
              disabled={step === 0}
              className="px-4 py-2 rounded-xl border bg-card text-[13px] shadow-sm disabled:opacity-40 disabled:cursor-not-allowed hover:bg-muted"
            >
              ← Sebelumnya
            </button>
            <div className="flex gap-2">
              {step < 2 ? (
                <button
                  onClick={() => setStep(Math.min(2, step + 1))}
                  className="px-4 py-2 rounded-xl bg-brand text-white text-[13px] font-medium hover:bg-brand-strong shadow-sm"
                >
                  Lanjut →
                </button>
              ) : null}
            </div>
          </div>
        </TabsContent>

        <TabsContent value="advanced" className="space-y-6">
          <div className="rounded-lg border border-warning/30 bg-warning-soft p-3 text-sm text-warning">
            ⚠️ YAML lanjutan — semua field tetap disimpan, termasuk field yang belum tersedia di formulir. Periksa pratinjau sebelum menyimpan.
          </div>

          <Card className="rounded-xl shadow-sm bg-card"><CardContent className="p-4">
            <h2 className="font-semibold mb-3">Contoh Gaya Bicara (Exemplar) — Lanjutan</h2>
            <p className="text-sm text-muted-foreground mb-3">Contoh dialog yang ditiru agen. Kosongkan untuk pakai bawaan natural. Ubah hanya jika Anda paham prompt engineering.</p>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <div className="flex justify-between items-center mb-1">
                  <Label>Exemplar Indonesia</Label>
                  <button onClick={()=>updateYaml((o)=>{ o.exemplars = o.exemplars || {}; o.exemplars.id = DEFAULT_EXEMPLAR_ID; })} className="text-xs flex items-center gap-1 px-2 py-1 bg-secondary rounded hover:bg-muted"><RotateCcw size={12}/>Kembalikan ke bawaan</button>
                </div>
                <Textarea value={exemplars.id || ''} onChange={(e:any)=>updateYaml((o)=>{ o.exemplars = o.exemplars || {}; if(e.target.value) o.exemplars.id = e.target.value; else delete o.exemplars.id; if(o.exemplars && !o.exemplars.id && !o.exemplars.en) delete o.exemplars; })} rows={8} placeholder={DEFAULT_EXEMPLAR_ID.slice(0,120)+'...'} className="font-mono text-xs" />
              </div>
              <div>
                <div className="flex justify-between items-center mb-1">
                  <Label>Exemplar English</Label>
                  <button onClick={()=>updateYaml((o)=>{ o.exemplars = o.exemplars || {}; o.exemplars.en = DEFAULT_EXEMPLAR_EN; })} className="text-xs flex items-center gap-1 px-2 py-1 bg-secondary rounded hover:bg-muted"><RotateCcw size={12}/>Reset to default</button>
                </div>
                <Textarea value={exemplars.en || ''} onChange={(e:any)=>updateYaml((o)=>{ o.exemplars = o.exemplars || {}; if(e.target.value) o.exemplars.en = e.target.value; else delete o.exemplars.en; if(o.exemplars && !o.exemplars.id && !o.exemplars.en) delete o.exemplars; })} rows={8} placeholder={DEFAULT_EXEMPLAR_EN.slice(0,120)+'...'} className="font-mono text-xs" />
              </div>
            </div>
          </CardContent></Card>

          <Card className="rounded-xl shadow-sm bg-card"><CardContent className="p-4">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <FileText size={14} />
                <span>Basis pengetahuan — YAML</span>
                <span className="text-xs">({km.length} karakter)</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {sections.map((s) => (
                  <span
                    key={s.name}
                    title={s.always_on ? 'Selalu dirender' : 'Kondisional (per intent)'}
                    className={`px-2 py-0.5 rounded text-xs border ${
                      s.always_on
                        ? 'bg-success-soft text-brand-strong border-brand/25'
                        : active.has(s.name)
                          ? 'bg-secondary text-foreground border-border'
                          : 'bg-secondary text-muted-foreground border-border'
                    }`}
                  >
                    {s.always_on ? '●' : active.has(s.name) ? '◉' : '○'} {s.name}
                  </span>
                ))}
              </div>
            </div>
            <Textarea
              aria-label="YAML basis pengetahuan" data-testid="kb-yaml" className="w-full h-96 bg-secondary text-foreground font-mono p-3 rounded border border-border text-sm focus:ring-2 focus:ring-brand outline-none"
              value={km}
              onChange={(e) => setKm(e.target.value)}
            />
            <p className="text-xs text-muted-foreground mt-2">Edit YAML langsung. Validasi berjalan live; simpan untuk buat versi baru.</p>
          </CardContent></Card>
        </TabsContent>
      </Tabs>

      {/* Mode teknisi — collapsed by default, contains Preview, Riwayat, YAML editor */}
      <div className="rounded-xl border bg-card shadow-sm overflow-hidden">
        <button
          onClick={() => setTechOpen(!techOpen)}
          className="w-full flex items-center justify-between px-4 py-3 text-left hover:bg-muted/40 transition-colors"
          aria-expanded={techOpen}
        >
          <span className="flex items-center gap-2 text-[13px] font-semibold"><Wrench size={14} /> Mode teknisi</span>
          <span className="flex items-center gap-2 text-xs text-muted-foreground">
            <span className="hidden sm:inline">{techOpen ? 'Sembunyikan' : 'Tampilkan detail teknis'}</span>
            {techOpen ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </span>
        </button>
        {techOpen && (
          <div className="border-t divide-y">
            {/* Preview Prompt */}
            <div className="p-4">
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-[13px] font-semibold flex items-center gap-2"><FileText size={14} /> Preview Prompt</h3>
                <label className="flex items-center gap-2 text-xs text-muted-foreground">
                  Jenis pertanyaan
                  <select
                    value={intent}
                    onChange={(e) => setIntent(e.target.value)}
                    className="bg-secondary border border-border rounded px-2 py-1 text-xs"
                  >
                    {INTENTS.map((i) => (<option key={i} value={i}>{i}</option>))}
                  </select>
                </label>
              </div>
              <div className="flex flex-wrap items-end gap-3 mb-3">
                <label className="grid gap-1 text-xs">Bahasa pratinjau
                  <select aria-label="Bahasa pratinjau pengetahuan" className="min-h-11 rounded-lg border bg-card px-3" value={previewLocale} onChange={(e) => setPreviewLocale(e.target.value === 'en' ? 'en' : 'id')}><option value="id">Indonesia</option><option value="en">English</option></select>
                </label>
                <label className="grid gap-1 text-xs">Konteks pratinjau
                  <select aria-label="Konteks pratinjau pengetahuan" className="min-h-11 rounded-lg border bg-card px-3" value={previewContext} onChange={(e) => setPreviewContext(e.target.value)}><option value="hero">Beranda</option><option value="pricing">Harga</option><option value="language">Bahasa</option><option value="use-case">Use-case</option></select>
                </label>
              </div>
              <p className="text-xs text-muted-foreground mb-2">Pratinjau memakai draft pengetahuan saat ini dan {demoConfig ? 'draft perilaku & suara di halaman ini' : 'perilaku & suara tersimpan'}. Ini susunan instruksi, bukan jawaban AI atau panggilan.</p>
              {previewBusy && <p role="status" className="text-sm text-muted-foreground">Memuat pratinjau draft…</p>}
              <div className="text-xs text-muted-foreground mb-2">Untuk <b>{intent}</b> → {preview?.sections.join(' → ') || '—'} · {preview?.chars || 0} karakter</div>
              {pvError && <div role="alert" className="text-destructive text-xs flex flex-wrap items-center gap-2 mb-2"><AlertTriangle size={12} />Pratinjau gagal. Draft tetap ada. {pvError}<button className="min-h-11 rounded-lg border px-3 text-foreground" onClick={() => setPreviewRetry(v => v + 1)}>Coba lagi pratinjau</button></div>}
              {preview && !pvError && (
                <>
                  <pre data-testid="kb-preview" className="bg-secondary text-foreground p-3 rounded-xl text-xs whitespace-pre-wrap overflow-x-auto border max-h-96 overflow-y-auto">{preview.text}</pre>
                  <div className="text-xs text-muted-foreground mt-2">{preview.chars} karakter ({preview.sections.length}/{sections.length} bagian)</div>
                </>
              )}
            </div>
            {/* Riwayat Versi */}
            <div className="p-4">
              <div className="flex items-center gap-2 mb-2 text-[13px] font-semibold"><History size={14} /> Riwayat Versi</div>
              {versions.length === 0 ? (
                <p className="text-xs text-muted-foreground">Belum ada versi tersimpan.</p>
              ) : (
                <div className="flex max-h-64 overflow-auto flex-wrap gap-2">
                  {[...versions].reverse().map((n) => (
                    <button key={n} disabled={restoring || saving} data-testid={`kb-restore-${n}`} onClick={() => restore(n)} className="px-3 py-1.5 rounded-xl text-xs bg-card border shadow-sm hover:bg-muted">
                      Muat v{n}
                    </button>
                  ))}
                </div>
              )}
              <p className="text-xs text-muted-foreground mt-2">Memuat versi lama mengisi editor — tekan Simpan untuk menulis versi baru.</p>
            </div>
          </div>
        )}
      </div>

      {(status || (error && !showErrorBanner)) && (
        <div className="flex items-center gap-2">
          {status && <span role="status" className="text-xs text-brand">{status}</span>}
          {error && !showErrorBanner && (
            <span className="text-xs text-destructive flex items-center gap-1">
              <AlertTriangle size={12} />
              {error}
            </span>
          )}
        </div>
      )}
    </div>
  );
}
