'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Check,
  Loader2,
  Lock,
  PanelRight,
  SlidersHorizontal,
  X,
  Plus,
  RefreshCw,
  Send,
  Trash2,
  Wand2,
} from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { AgentFlowDiagram } from '@/components/flow/agent-flow-diagram';
import { GuidedProceduresPanel } from '@/components/agents/GuidedProceduresPanel';
import { GuidedWorkflowPanel } from '@/components/agents/GuidedWorkflowPanel';
import { Pane, PaneBody, PaneHeader, Workspace } from '@/components/layout/prototype-workspace';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import {
  applyTemplate,
  fetchFlow,
  previewInstructions,
  saveFlow,
} from '@/lib/flow/api';
import { endLabel, greetingOf, journey, sampleNow, stages as buildStages } from '@/lib/flow/journey';
import { fetchAutomations, type Automation } from '@/lib/flow/api';
import { parseHours } from '@/lib/business-hours';
import { useAgentMe, usePersonas } from '@/lib/queries';
import { effectivePersonaId, findPersona, personaDisplay } from '@/lib/persona-cards';
import type { Journey, Stage } from '@/lib/flow/journey';
import type { FieldType, Flow, FlowField, FlowPayload, FlowNeed, FlowTemplate, NeedAction } from '@/lib/flow/types';

/**
 * Alur agen (K19, K22, K20).
 *
 * Pemilik mengatur *apa* — kebutuhan, data bertipe, tindak lanjut, jalur bawaan —
 * bukan naskah. Instruksi agen disusun backend dari alur ini, dan pratinjau di
 * panel "Instruksi untuk agen" adalah keluaran renderer backend, bukan salinan.
 *
 * Contoh panggilan dihitung modul murni (`lib/flow/journey`), bukan model, jadi
 * berubah seketika saat pemilik mengubah alur. Layar menyatakan itu contoh.
 */

type PathKey = string; // `need:<id>` atau `default:<id>`

const DEFAULT_PATHS = [
  { id: 'faq', title: 'Pertanyaan umum', opening: 'Jam buka sampai jam berapa?' },
  { id: 'human', title: 'Minta bicara dengan orang', opening: 'Saya mau bicara dengan orang.' },
  { id: 'closed', title: 'Di luar jam layanan', opening: 'Saya mau reservasi meja untuk empat orang besok malam.' },
  { id: 'silence', title: 'Pelanggan diam', opening: '(pelanggan tidak bersuara setelah sapaan)' },
  { id: 'spam', title: 'Panggilan penawaran', opening: 'Saya mau menawarkan promo pinjaman untuk usaha Anda.' },
] as const;

const LOCKED_ROWS = [
  { id: 'human', title: 'Minta bicara dengan orang', desc: 'Agen tidak menahan pelanggan. Namanya dicatat dan permintaannya diteruskan ke staf.' },
  { id: 'noPromise', title: 'Tanpa janji ketersediaan atau harga', desc: 'Agen tidak memastikan slot, stok, atau harga yang tidak ada di Pengetahuan. Tim Anda yang mengonfirmasi.' },
  { id: 'privacy', title: 'Data sensitif', desc: 'Agen tidak pernah meminta nomor kartu, kode OTP, atau kata sandi.' },
];
const LOCKED_IDS = new Set(LOCKED_ROWS.map((row) => row.id));
const DEFAULT_IDS = new Set<string>(DEFAULT_PATHS.map((path) => path.id));

const SCENARIOS = [
  { id: 'open', label: 'Dalam jam layanan' },
  { id: 'closed', label: 'Di luar jam layanan' },
  { id: 'faq', label: 'Pertanyaan umum' },
  { id: 'human', label: 'Minta bicara dengan orang' },
  { id: 'silence', label: 'Pelanggan diam' },
  { id: 'spam', label: 'Panggilan penawaran' },
] as const;
type Scenario = (typeof SCENARIOS)[number]['id'];

const ACTION_LABEL: Record<NeedAction, string> = {
  capture: 'Catat permintaan',
  handoff: 'Teruskan ke staf',
  link: 'Kirim tautan',
  answer: 'Jawab saja',
};

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export default function AlurAgenPage() {
  const { t } = useT();
  const [payload, setPayload] = useState<FlowPayload | null>(null);
  const [flow, setFlow] = useState<Flow | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<PathKey>('');
  const [opening, setOpening] = useState<string>('');
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [instructions, setInstructions] = useState<string>('');
  const [instructionsOpen, setInstructionsOpen] = useState(false);
  const [openEdit, setOpenEdit] = useState<number | null>(null);
  const [activeStep, setActiveStep] = useState(3);
  const [scenario, setScenario] = useState<Scenario>('open');
  const [templateChoice, setTemplateChoice] = useState<FlowTemplate>('receptionist');
  const [templateBusy, setTemplateBusy] = useState(false);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [mobilePane, setMobilePane] = useState<'settings' | 'inspector' | null>(null);
  const [needPreset, setNeedPreset] = useState('');
  const [view, setView] = useState<'langkah' | 'alur' | 'sop'>('langkah');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchFlow();
      setPayload(data);
      setFlow(data.draft);
      setTemplateChoice(data.draft.template);
      const firstOn = data.draft.needs.find((n) => n.on) || data.draft.needs[0];
      setSelected(firstOn ? `need:${firstOn.id}` : 'default:faq');
      setOpening(firstOn?.when[0] || 'Jam buka sampai jam berapa?');
    } catch (e) {
      setError(apiErrorMessage(e, t.common.httpError));
    } finally {
      setLoading(false);
    }
  }, [t.common.httpError]);

  useEffect(() => {
    void load();
  }, [load]);

  const dirty = useMemo(
    () => !!flow && !!payload && JSON.stringify(flow) !== JSON.stringify(payload.published),
    [flow, payload],
  );

  // Perubahan alur yang belum disimpan dilindungi saat pengguna meninggalkan halaman.
  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);

  const selectedNeed = useMemo<FlowNeed | null>(() => {
    if (!flow || !selected.startsWith('need:')) return null;
    return flow.needs.find((n) => n.id === selected.slice(5)) || null;
  }, [flow, selected]);

  const catalogue = payload?.catalog;
  const selectedDefault = selected.startsWith('default:') ? selected.slice(8) : null;

  // §6.5 — data NYATA, bukan contoh karangan: otomasi tenant dibaca dari API yang
  // sama dengan halaman Otomasi, dan jam layanan diurai dari Pengetahuan.
  const [automations, setAutomations] = useState<Automation[]>([]);
  const agentQ = useAgentMe();
  useEffect(() => {
    let cancelled = false;
    void fetchAutomations().then((list) => {
      if (!cancelled) setAutomations(list?.items ?? []);
    }).catch(() => {
      if (!cancelled) setAutomations([]);
    });
    return () => { cancelled = true; };
  }, []);

  // Persona dan sapaan dari sumber yang sama dengan Atur agen (draf, lalu versi terbit).
  const personasQ = usePersonas();
  const personaName = useMemo(() => {
    const draft = (agentQ.data?.draft ?? {}) as Record<string, unknown>;
    const published = (agentQ.data?.published ?? {}) as Record<string, unknown>;
    const hit = findPersona(personasQ.data?.personas ?? [], effectivePersonaId(draft, published));
    return hit ? personaDisplay(hit).short : 'agen';
  }, [agentQ.data, personasQ.data]);
  const ownGreeting = String(((agentQ.data?.draft ?? {}) as Record<string, unknown>).greeting || '');

  const businessHoursText = useMemo(() => {
    const draft = (agentQ.data?.draft ?? {}) as Record<string, unknown>;
    const kb = (draft.kb_basic ?? {}) as Record<string, unknown>;
    return String(kb.business_hours || draft.business_hours || '');
  }, [agentQ.data]);

  const hoursForSample = useMemo(() => {
    const parsed = parseHours(businessHoursText);
    if (!parsed.open || !parsed.close) return null;
    return { mode: parsed.mode === 'always' ? '24' : 'range', open: parsed.open, close: parsed.close };
  }, [businessHoursText]);

  const journeyCtx = useMemo(() => {
    const tenant = { name: payload?.context.name || 'Bisnis Anda', greeting: ownGreeting, hours: hoursForSample };
    return { tenant, automations, personaName };
  }, [payload, automations, hoursForSample, personaName, ownGreeting]);

  const activeJourney = useMemo<Journey | null>(() => {
    if (!flow) return null;
    const closed = selectedDefault === 'closed';
    const ctx = {
      tenant: {
        name: payload?.context.name || 'Bisnis Anda',
        greeting: ownGreeting,
        // Jam nyata dari Pengetahuan; bila belum diisi, contoh memakai 10.00–22.00
        // dan halaman menyatakannya (lihat `hoursNote`).
        hours: hoursForSample,
      },
      personaName,
      now: sampleNow(hoursForSample, closed),
      automations,
    };
    const openingText =
      selectedDefault
        ? DEFAULT_PATHS.find((p) => p.id === selectedDefault)?.opening || 'Halo'
        : opening || selectedNeed?.when[0] || 'Halo';
    if (selectedDefault === 'silence') {
      return {
        opening: openingText, turns: [], need: null, phrase: null, fields: [],
        human: false, end: null, text: 'Agen menanyakan sekali apakah pelanggan masih di sana, lalu menutup dengan sopan.',
        closed: false, trace: [],
      };
    }
    return journey(flow, ctx, openingText);
  }, [flow, opening, payload, selectedDefault, selectedNeed, hoursForSample, automations, personaName, ownGreeting]);

  const stageList: Stage[] = useMemo(() => {
    if (!activeJourney || !flow) return [];
    const ctx = {
      tenant: { name: payload?.context.name || 'Bisnis Anda', greeting: ownGreeting, hours: hoursForSample },
      personaName,
      automations,
    };
    if (selectedDefault === 'silence') {
      return [
        { n: 1, title: 'Menyapa', lines: [{ who: 'agent', text: greetingOf(ctx.tenant, personaName) }] },
        { n: 2, title: 'Mengenali kebutuhan', lines: [], skipped: 'Tidak ada ucapan pelanggan yang dikenali.' },
        { n: 3, title: 'Menanyakan data', lines: [], skipped: 'Tidak ada data yang ditanyakan.' },
        {
          n: 4, title: 'Menindaklanjuti',
          lines: [{ who: 'agent', text: 'Apakah masih di sana?' }, { who: 'agent', text: 'Baik, saya tutup. Terima kasih sudah menghubungi kami.' }],
          outcome: 'Tidak ada yang dicatat.',
        },
        { n: 5, title: 'Setelah panggilan', lines: [], skipped: 'Panggilan ditutup tanpa tindak lanjut.' },
      ];
    }
    return buildStages(activeJourney, ctx);
  }, [activeJourney, flow, payload, selectedDefault, hoursForSample, automations, personaName, ownGreeting]);

  const activeStage = stageList[Math.min(activeStep, stageList.length) - 1] ?? stageList[0] ?? null;
  const diagramSteps = stageList.map((stage) => {
    const summary = stage.skipped
      ? 'Dilewati: ' + stage.skipped
      : stage.n === 2
        ? selectedNeed?.name || 'Ikuti aturan umum.'
        : stage.n === 3
          ? (selectedNeed?.fields.length ? selectedNeed.fields.length + ' data ditanyakan.' : 'Tidak ada data tambahan.')
          : stage.n === 4
            ? stage.outcome || stage.lines.at(-1)?.text || 'Tindak lanjut.'
            : stage.lines.at(-1)?.text || 'Panggilan ditutup.';
    return { n: stage.n, title: stage.title, summary, skipped: stage.skipped };
  });
  const branchConditions = (selectedNeed?.fields || [])
    .filter((field) => field.type === 'number' && field.max != null)
    .map((field) => (field.label || 'Angka') + ' lebih dari ' + field.max);
  const branch = branchConditions.length
    ? { conditions: branchConditions, taken: activeJourney?.fields.some((field) => field.status === 'over') ?? false }
    : undefined;
  const automationChoices = [
    { id: '', label: 'Tanpa otomasi' },
    ...automations.map((item) => ({
      id: item.id,
      label: item.live?.name || item.draft?.name || 'Otomasi',
    })),
  ];

  function chooseScenario(next: Scenario) {
    setScenario(next);
    if (next === 'open') {
      const first = flow?.needs.find((item) => item.on) || flow?.needs[0];
      setSelected(first ? `need:${first.id}` : 'default:faq');
      setOpening(first?.when[0] || '');
      setActiveStep(2);
      return;
    }
    setSelected(`default:${next}`);
    setOpening('');
    setActiveStep(next === 'silence' ? 2 : 4);
  }

  // ------------------------------------------------------------ perubahan --

  const patchFlow = useCallback((updater: (draft: Flow) => void) => {
    setFlow((current) => {
      if (!current) return current;
      const next = clone(current);
      updater(next);
      return next;
    });
  }, []);

  const updateNeed = useCallback(
    (needId: string, updater: (need: FlowNeed) => void) => {
      patchFlow((draft) => {
        const need = draft.needs.find((n) => n.id === needId);
        if (need) updater(need);
      });
    },
    [patchFlow],
  );

  const moveField = (needId: string, index: number, delta: number) => {
    updateNeed(needId, (need) => {
      const target = index + delta;
      if (target < 0 || target >= need.fields.length) return;
      const [item] = need.fields.splice(index, 1);
      need.fields.splice(target, 0, item);
    });
  };

  const addNeed = () => {
    if (!flow || !payload) return;
    const preset = needPreset ? payload.catalog.needLibrary?.[needPreset] : undefined;
    const id = `n_${Date.now().toString(36)}`;
    const next: FlowNeed = preset
      ? { ...preset, id, on: true, when: [...(preset.when || [])], fields: (preset.fields || []).map((field) => ({ ...field })) }
      : { id, lib: '', on: true, name: 'Kebutuhan baru', when: [], fields: [{ key: 'nama', label: 'Nama', type: 'text', req: true, ask: 'Atas nama siapa?' }], action: 'capture', link: '', automation: '' };
    patchFlow((draft) => { draft.needs.push(next); });
    setSelected(`need:${id}`);
    setOpening(next.when[0] || '');
    setScenario('open');
    setActiveStep(3);
    setOpenEdit(null);
    setNeedPreset('');
  };

  const removeNeed = (needId: string) => {
    patchFlow((draft) => {
      draft.needs = draft.needs.filter((n) => n.id !== needId);
    });
    setSelected('default:faq');
  };

  const save = async () => {
    if (!flow) return;
    setSaving(true);
    try {
      const result = await saveFlow(flow);
      setPayload((current) => (current ? { ...current, draft: result.draft, published: result.published, dirty: result.dirty, checks: result.checks } : current));
      setFlow(result.draft);
      const errors = result.checks.filter((c) => c.level === 'error').length;
      toast.success(errors ? `Draf tersimpan. ${errors} masalah perlu diperbaiki sebelum terbit.` : 'Draf alur tersimpan.');
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSaving(false);
    }
  };

  const publish = async () => {
    if (!flow) return;
    const errors = (payload?.checks || []).filter((c) => c.level === 'error');
    if (errors.length) {
      toast.error(`Perbaiki dulu ${errors.length} masalah di Periksa alur.`);
      return;
    }
    setPublishing(true);
    try {
      await saveFlow(flow);
      const { apiFetch } = await import('@/lib/api');
      await apiFetch('/api/agents/me/publish', { method: 'POST' });
      toast.success('Alur diterbitkan. Agen memakai alur ini pada panggilan berikutnya.');
      await load();
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setPublishing(false);
    }
  };

  const discard = () => {
    if (!payload) return;
    setFlow(payload.draft === payload.published ? payload.draft : payload.published);
    toast.success('Perubahan dibuang.');
  };

  const loadInstructions = async () => {
    try {
      const result = await previewInstructions(flow);
      setInstructions(result.instructions);
      setInstructionsOpen(true);
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    }
  };

  async function installTemplate() {
    if (!flow || templateBusy) return;
    if (!window.confirm('Terapkan template ini? Daftar kebutuhan saat ini akan diganti.')) return;
    setTemplateBusy(true);
    try {
      await applyTemplate({ template: templateChoice, vertical: payload?.context.vertical });
      await load();
      toast.success('Template diterapkan.');
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setTemplateBusy(false);
    }
  }

  // ------------------------------------------------------------------- UI --

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }
  if (error) {
    return (
      <Card>
        <CardContent className="flex flex-col items-start gap-3 p-6">
          <p className="text-sm text-muted-foreground">{error}</p>
          <Button onClick={() => void load()} variant="outline">
            <RefreshCw className="mr-2 h-4 w-4" /> Muat ulang
          </Button>
        </CardContent>
      </Card>
    );
  }
  if (!flow || !payload) return null;

  const errors = payload.checks.filter((c) => c.level === 'error');
  const warns = payload.checks.filter((c) => c.level === 'warn');

  return (
    <div className="flex min-h-0 flex-col gap-4 xl:h-[calc(100dvh-104px)] xl:overflow-hidden" data-testid="alur-workspace">
      <h2 className="sr-only">Alur &amp; SOP agen</h2>
      <div className="flex shrink-0 flex-wrap items-center gap-1.5" role="group" aria-label="Tampilan halaman alur">
        <button
          type="button"
          aria-pressed={view === 'langkah'}
          onClick={() => setView('langkah')}
          className={view === 'langkah'
            ? 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--primary))] bg-[hsl(var(--accent))] px-2.5 text-xs font-semibold text-[hsl(var(--accent-foreground))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'
            : 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--border))] px-2.5 text-xs text-muted-foreground hover:bg-[hsl(var(--secondary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'}
        >
          Langkah alur
        </button>
        <button
          type="button"
          aria-pressed={view === 'alur'}
          onClick={() => setView('alur')}
          className={view === 'alur'
            ? 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--primary))] bg-[hsl(var(--accent))] px-2.5 text-xs font-semibold text-[hsl(var(--accent-foreground))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'
            : 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--border))] px-2.5 text-xs text-muted-foreground hover:bg-[hsl(var(--secondary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'}
        >
          Alur percakapan
        </button>
        <button
          type="button"
          aria-pressed={view === 'sop'}
          onClick={() => setView('sop')}
          className={view === 'sop'
            ? 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--primary))] bg-[hsl(var(--accent))] px-2.5 text-xs font-semibold text-[hsl(var(--accent-foreground))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'
            : 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--border))] px-2.5 text-xs text-muted-foreground hover:bg-[hsl(var(--secondary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'}
        >
          SOP
        </button>
      </div>
      {view === 'langkah' ? (
        <div className="min-h-0 flex-1 overflow-y-auto pr-0.5" data-testid="alur-langkah-view">
          <GuidedWorkflowPanel />
        </div>
      ) : view === 'alur' ? (
      <>
      {mobilePane ? (
        <button
          type="button"
          aria-label="Tutup panel"
          className="fixed inset-0 z-40 bg-black/30 xl:hidden"
          onClick={() => setMobilePane(null)}
        />
      ) : null}
      <Workspace className="min-h-0 flex-1">
        <Pane
          label="Pengaturan alur agen"
          testId="alur-settings-pane"
          className={mobilePane === 'settings' ? 'fixed inset-x-3 bottom-3 top-3 z-50 flex xl:static xl:inset-auto xl:z-auto' : 'hidden xl:flex'}
        >
          <PaneHeader
            title="Pengaturan"
            meta={`${flow.needs.length} kebutuhan`}
            actions={<Button variant="ghost" size="icon" aria-label="Tutup pengaturan" className="xl:hidden" onClick={() => setMobilePane(null)}><X className="h-4 w-4" /></Button>}
          />
          <PaneBody className="space-y-4 p-3">
            <section aria-labelledby="needs-heading">
              <div className="flex items-center justify-between px-1 pb-2">
                <h3 id="needs-heading" className="text-xs font-semibold text-[hsl(var(--muted-foreground))]">Kebutuhan</h3>
                <span className="text-xs text-[hsl(var(--muted-foreground))]">{flow.needs.length}</span>
              </div>
              <div className="flex flex-col gap-0.5">
                {flow.needs.map((need) => (
                  <button
                    key={need.id}
                    type="button"
                    onClick={() => {
                      setSelected(`need:${need.id}`);
                      setOpening(need.when[0] || '');
                      setScenario('open');
                      setActiveStep(3);
                      setOpenEdit(null);
                    }}
                    className="vn-row"
                    aria-current={selected === `need:${need.id}` ? 'true' : undefined}
                    data-active={selected === `need:${need.id}` ? 'true' : undefined}
                  >
                    <span className="truncate">{need.name || 'Kebutuhan tanpa nama'}</span>
                    <span className="vn-row__hint">{need.on ? ACTION_LABEL[need.action] : 'Nonaktif'}</span>
                  </button>
                ))}
                <div className="my-1 h-px bg-[hsl(var(--border))]" />
                {DEFAULT_PATHS.map((path) => (
                  <button
                    key={path.id}
                    type="button"
                    onClick={() => {
                      setSelected(`default:${path.id}`);
                      setScenario(path.id as Scenario);
                      setActiveStep(path.id === 'silence' ? 2 : 4);
                      setOpenEdit(null);
                    }}
                    className="vn-row"
                    aria-current={selected === `default:${path.id}` ? 'true' : undefined}
                    data-active={selected === `default:${path.id}` ? 'true' : undefined}
                  >
                    <span className="truncate">{path.title}</span>
                    <span className="vn-row__hint">{LOCKED_IDS.has(path.id) ? 'Terkunci' : 'Jalur bawaan'}</span>
                  </button>
                ))}
                <div className="my-1 h-px bg-[hsl(var(--border))]" />
                {LOCKED_ROWS.filter((row) => !DEFAULT_IDS.has(row.id)).map((row) => (
                  <div key={row.id} className="vn-row vn-row--locked">
                    <span className="flex items-center gap-2 truncate"><Lock className="h-3.5 w-3.5" aria-hidden /> {row.title}</span>
                    <span className="vn-row__hint">Terkunci</span>
                  </div>
                ))}
              </div>
              <div className="mt-2 flex gap-1.5">
                <select
                  aria-label="Pilih preset kebutuhan"
                  className="vn-select h-9 min-w-0 flex-1 text-xs"
                  value={needPreset}
                  onChange={(event) => setNeedPreset(event.target.value)}
                >
                  <option value="">Kebutuhan baru</option>
                  {Object.entries(catalogue?.needLibrary || {}).map(([id, preset]) => (
                    <option key={id} value={id}>{preset.name}</option>
                  ))}
                </select>
                <Button variant="outline" size="icon" aria-label="Tambah kebutuhan" onClick={addNeed}>
                  <Plus className="h-4 w-4" />
                </Button>
              </div>
            </section>

            <section aria-labelledby="template-heading" className="border-t border-[hsl(var(--border))] pt-4">
              <h3 id="template-heading" className="px-1 pb-2 text-xs font-semibold text-[hsl(var(--muted-foreground))]">Template</h3>
              <select
                aria-label="Template alur"
                className="vn-select h-9"
                value={templateChoice}
                onChange={(event) => setTemplateChoice(event.target.value as FlowTemplate)}
              >
                {(payload.catalog.agentTemplates || []).map((template) => (
                  <option key={template.id} value={template.id}>{template.name}</option>
                ))}
              </select>
              <Button variant="outline" size="sm" className="mt-2 w-full" loading={templateBusy} onClick={() => void installTemplate()}>
                Terapkan template
              </Button>
            </section>

            <section aria-labelledby="checks-heading" className="border-t border-[hsl(var(--border))] pt-4">
              <div className="flex items-center justify-between px-1 pb-2">
                <h3 id="checks-heading" className="text-xs font-semibold text-[hsl(var(--muted-foreground))]">Periksa alur</h3>
                {errors.length > 0 ? <span className="text-xs text-destructive">{errors.length} menahan</span> : <Check className="h-3.5 w-3.5 text-[hsl(var(--brand))]" aria-hidden />}
              </div>
              <div className="space-y-2 px-1">
                {errors.length === 0 && warns.length === 0 ? (
                  <p className="text-xs text-[hsl(var(--muted-foreground))]">Tidak ada masalah.</p>
                ) : null}
                {payload.checks.map((item, index) => (
                  <button
                    key={`${item.level}-${index}`}
                    type="button"
                    className="flex w-full items-start gap-2 rounded-lg px-1 py-1 text-left text-xs text-[hsl(var(--muted-foreground))] hover:bg-[hsl(var(--secondary))]"
                    onClick={() => {
                      const targetNeed = item.need ? flow.needs.find((n) => n.id === item.need || n.name === item.need) : null;
                      if (targetNeed) {
                        setSelected(`need:${targetNeed.id}`);
                        setScenario('open');
                        setActiveStep(3);
                      }
                    }}
                    disabled={!item.need}
                  >
                    <AlertTriangle className={item.level === 'error' ? 'mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive' : 'mt-0.5 h-3.5 w-3.5 shrink-0'} aria-hidden />
                    <span>{item.text}</span>
                  </button>
                ))}
              </div>
              <Button variant="outline" size="sm" className="mt-2 w-full" onClick={() => setRulesOpen(true)}>
                Aturan umum
              </Button>
            </section>

            <section aria-labelledby="instructions-heading" className="border-t border-[hsl(var(--border))] pt-4">
              <h3 id="instructions-heading" className="px-1 pb-2 text-xs font-semibold text-[hsl(var(--muted-foreground))]">Instruksi untuk agen</h3>
              <p className="px-1 text-xs leading-relaxed text-[hsl(var(--muted-foreground))]">Disusun dari alur ini di server.</p>
              <Button variant="outline" size="sm" className="mt-2 w-full" onClick={() => void loadInstructions()}>
                {instructionsOpen ? 'Muat ulang instruksi' : 'Lihat instruksi'}
              </Button>
              {instructionsOpen ? <pre className="vn-pre mt-2 max-h-64 overflow-auto text-[11px]" aria-label="Instruksi untuk agen">{instructions}</pre> : null}
            </section>
          </PaneBody>
        </Pane>

        <Pane label="Alur agen" testId="alur-main-pane" className={mobilePane ? 'hidden xl:flex' : undefined}>
          <PaneHeader
            title="Alur agen suara"
            meta={selectedNeed?.name || DEFAULT_PATHS.find((path) => path.id === selectedDefault)?.title || 'Contoh alur'}
            actions={
              <div className="flex items-center gap-1">
                <span className="vn-chip">{dirty ? 'Draf' : 'Terbit'}</span>
                <Button variant="ghost" size="icon" aria-label="Buka pengaturan" className="xl:hidden" onClick={() => setMobilePane('settings')}><SlidersHorizontal className="h-4 w-4" /></Button>
                <Button variant="ghost" size="icon" aria-label="Buka rincian tahap" className="xl:hidden" onClick={() => setMobilePane('inspector')}><PanelRight className="h-4 w-4" /></Button>
              </div>
            }
          />
          <PaneBody className="space-y-4 p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => void load()} aria-label="Muat ulang alur">
                <RefreshCw className="mr-2 h-3.5 w-3.5" /> Muat ulang
              </Button>
              <Button variant="outline" size="sm" onClick={discard} disabled={!dirty}>
                Buang perubahan
              </Button>
              <Button variant="outline" size="sm" onClick={() => void save()} disabled={!dirty || saving}>
                {saving ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin motion-reduce:animate-none" /> : <Check className="mr-2 h-3.5 w-3.5" />} Simpan draf
              </Button>
              <Button size="sm" onClick={() => void publish()} disabled={publishing || errors.length > 0}>
                {publishing ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin motion-reduce:animate-none" /> : <Send className="mr-2 h-3.5 w-3.5" />} Terbitkan
              </Button>
            </div>

            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_170px]">
              <div className="space-y-1.5">
                <Label htmlFor="opening">Ucapan pelanggan</Label>
                <Input
                  id="opening"
                  value={opening}
                  onChange={(event) => setOpening(event.target.value)}
                  placeholder="Saya mau sewa villa untuk tiga tamu mulai lusa"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="scenario">Skenario</Label>
                <select id="scenario" className="vn-select h-9" value={scenario} onChange={(event) => chooseScenario(event.target.value as Scenario)}>
                  {SCENARIOS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </select>
              </div>
            </div>
            <p className="text-xs leading-relaxed text-[hsl(var(--muted-foreground))]" data-testid="alur-evidence">
              Ini contoh percakapan, bukan panggilan sungguhan. Untuk mencoba model aslinya, buka <Link className="underline" href="/agents/uji">Uji agen</Link>.
              {hoursForSample ? ` Jam layanan: ${hoursForSample.open}–${hoursForSample.close}.` : ' Jam layanan belum diisi; contoh memakai 10.00–22.00.'}
            </p>

            <AgentFlowDiagram steps={diagramSteps} active={activeStep} branch={branch} onSelect={setActiveStep} />

            <div className="rounded-xl border border-[hsl(var(--border))] p-4" data-testid="alur-outcome">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">Hasil contoh</h3>
                <span className="vn-chip">{activeJourney ? endLabel(activeJourney.end) : 'Contoh'}</span>
              </div>
              {activeJourney?.end === 'request' && selectedNeed ? (
                <div className="vn-ticket mt-3">
                  <p className="vn-ticket__name">{selectedNeed.name}</p>
                  <p className="vn-ticket__need">{activeJourney.fields.filter((field) => field.v).map((field) => field.v).join(', ') || 'Data belum terbaca'}</p>
                  <span className="vn-ticket__tag">Perlu keputusan</span>
                </div>
              ) : activeJourney?.end === 'staff' ? (
                <div className="vn-ticket vn-ticket--staff mt-3">
                  <p className="vn-ticket__name">{selectedNeed?.name || 'Permintaan pelanggan'}</p>
                  <p className="vn-ticket__need">Diteruskan ke staf. Tim Anda dikabari.</p>
                  <span className="vn-ticket__tag">Perlu bantuan staf</span>
                </div>
              ) : (
                <p className="mt-2 text-sm leading-relaxed text-[hsl(var(--muted-foreground))]">{activeJourney?.text || 'Belum ada hasil.'}</p>
              )}
            </div>
          </PaneBody>
        </Pane>

        <Pane
          label="Rincian tahap"
          testId="alur-inspector-pane"
          className={mobilePane === 'inspector' ? 'fixed inset-x-3 bottom-3 top-3 z-50 flex xl:static xl:inset-auto xl:z-auto' : 'hidden xl:flex'}
        >
          <PaneHeader
            title="Rincian tahap"
            meta={activeStage?.title}
            actions={<Button variant="ghost" size="icon" aria-label="Tutup rincian" className="xl:hidden" onClick={() => setMobilePane(null)}><X className="h-4 w-4" /></Button>}
          />
          <PaneBody className="space-y-3 p-4">
            {!activeStage ? <p className="text-sm text-muted-foreground">Pilih tahap pada diagram.</p> : null}
            {activeStage?.n === 1 ? (
              <div className="space-y-2">
                <p className="text-sm leading-relaxed">Sapaan memakai nama bisnis dan persona yang dipilih di Atur agen.</p>
                <p className="text-xs text-muted-foreground">{activeStage.lines[0]?.text}</p>
                <Button variant="outline" size="sm" asChild><Link href="/agents/config">Atur sapaan</Link></Button>
              </div>
            ) : null}

            {activeStage?.n === 2 && selectedNeed ? (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-need-name">Nama kebutuhan</Label>
                  <Input id="inspector-need-name" value={selectedNeed.name} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.name = event.target.value; })} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-need-when">Contoh ucapan</Label>
                  <Input id="inspector-need-when" value={selectedNeed.when.join(', ')} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.when = event.target.value.split(',').map((value) => value.trim()).filter(Boolean); })} />
                  <p className="text-xs text-muted-foreground">Pisahkan dengan koma.</p>
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={selectedNeed.on} onCheckedChange={(checked) => updateNeed(selectedNeed.id, (need) => { need.on = checked; })} /> Aktif
                </label>
                <Button variant="ghost" size="sm" className="text-destructive" onClick={() => removeNeed(selectedNeed.id)}><Trash2 className="mr-2 h-4 w-4" /> Hapus kebutuhan</Button>
              </div>
            ) : null}

            {activeStage?.n === 3 && selectedNeed ? (
              <div className="space-y-3">
                <ul className="divide-y divide-[hsl(var(--border))] rounded-lg border border-[hsl(var(--border))]">
                  {selectedNeed.fields.map((field) => {
                    const found = activeJourney?.fields.find((item) => item.f.key === field.key);
                    return (
                      <li key={field.key} className="flex items-start justify-between gap-2 px-3 py-2.5">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium">{field.label || 'Data tanpa nama'}</p>
                          <p className="mt-0.5 text-xs text-muted-foreground">{found?.v || field.ask || 'Belum ada contoh jawaban.'}</p>
                        </div>
                        <span className="shrink-0 text-[11px] text-muted-foreground">{found?.v ? 'Terbaca' : field.req ? 'Wajib' : 'Opsional'}</span>
                      </li>
                    );
                  })}
                </ul>
                {selectedNeed.fields.length === 0 ? <p className="text-sm text-muted-foreground">Kebutuhan ini tidak menanyakan data.</p> : null}
                <Button variant="outline" size="sm" className="w-full" onClick={() => setOpenEdit(openEdit === 3 ? null : 3)}>
                  {openEdit === 3 ? 'Tutup editor data' : 'Ubah data yang ditanyakan'}
                </Button>
                {openEdit === 3 ? <StageEditor stage={3} need={selectedNeed} catalogue={catalogue} onChange={(updater) => updateNeed(selectedNeed.id, updater)} onMoveField={(index, delta) => moveField(selectedNeed.id, index, delta)} /> : null}
                <p className="text-xs leading-relaxed text-muted-foreground">Data yang sudah disebut dipakai kembali. Agen bertanya satu per giliran.</p>
              </div>
            ) : null}

            {activeStage?.n === 4 && selectedNeed ? (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-action">Tindak lanjut</Label>
                  <select id="inspector-action" className="vn-select" value={selectedNeed.action} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.action = event.target.value as NeedAction; })}>
                    {(catalogue?.actions || []).map((action) => <option key={action.id} value={action.id}>{action.label}</option>)}
                  </select>
                  <p className="text-xs text-muted-foreground">{catalogue?.actions.find((action) => action.id === selectedNeed.action)?.desc}</p>
                </div>
                {selectedNeed.action === 'link' ? (
                  <div className="space-y-1.5">
                    <Label htmlFor="inspector-link">Tautan yang dikirim</Label>
                    <Input id="inspector-link" value={selectedNeed.link} placeholder="https://" onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.link = event.target.value; })} />
                  </div>
                ) : null}
              </div>
            ) : null}

            {activeStage?.n === 5 ? (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-closing">Kalimat penutup</Label>
                  <Input id="inspector-closing" value={flow.closing || ''} onChange={(event) => patchFlow((draft) => { draft.closing = event.target.value; })} />
                </div>
                {selectedNeed ? (
                  <div className="space-y-1.5">
                    <Label htmlFor="inspector-automation">Otomasi tertaut</Label>
                    <select id="inspector-automation" className="vn-select" value={selectedNeed.automation} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.automation = event.target.value; })}>
                      {automationChoices.map((item) => <option key={item.id || 'none'} value={item.id}>{item.label}</option>)}
                    </select>
                  </div>
                ) : null}
              </div>
            ) : null}

            {![1, 2, 3, 4, 5].includes(activeStage?.n ?? 0) ? <p className="text-sm text-muted-foreground">Pilih tahap pada diagram.</p> : null}
            {activeStage && activeStage.n !== 1 && activeStage.n !== 2 && activeStage.lines.length > 0 ? (
              <details className="border-t border-[hsl(var(--border))] pt-3">
                <summary className="cursor-pointer text-sm font-medium text-[hsl(var(--primary))]">Percakapan contoh</summary>
                <ul className="mt-2 space-y-2">
                  {activeStage.lines.map((line, index) => (
                    <li key={`${line.who}-${index}`} className="text-sm">
                      <strong className="block text-xs text-foreground">{line.who === 'agent' ? 'Agen' : 'Pelanggan'}</strong>
                      <span className="text-muted-foreground">{line.text}</span>
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
          </PaneBody>
        </Pane>
      </Workspace>
      </>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto pr-0.5" data-testid="alur-sop-view">
          <GuidedProceduresPanel />
        </div>
      )}

      <Dialog open={rulesOpen} onOpenChange={setRulesOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Aturan umum</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="rules-hours">Di luar jam layanan</Label>
              <select id="rules-hours" className="vn-select" value={flow.rules.afterHours} onChange={(event) => patchFlow((draft) => { draft.rules.afterHours = event.target.value as Flow['rules']['afterHours']; })}>
                <option value="capture">Catat untuk tim</option>
                <option value="info">Sampaikan jam layanan</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="rules-unsure">Jika agen kurang yakin</Label>
              <select id="rules-unsure" className="vn-select" value={flow.rules.unsure} onChange={(event) => patchFlow((draft) => { draft.rules.unsure = event.target.value as Flow['rules']['unsure']; })}>
                <option value="escalate">Teruskan ke staf</option>
                <option value="reask">Tanya ulang sekali</option>
              </select>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={flow.rules.faq} onChange={(event) => patchFlow((draft) => { draft.rules.faq = event.target.checked; })} />
              Jawab pertanyaan umum
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={flow.rules.spam} onChange={(event) => patchFlow((draft) => { draft.rules.spam = event.target.checked; })} />
              Tutup panggilan penawaran
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={flow.rules.silence} onChange={(event) => patchFlow((draft) => { draft.rules.silence = event.target.checked; })} />
              Tutup saat pelanggan diam
            </label>
            <div className="border-t pt-3 text-xs text-muted-foreground">
              <p className="font-medium text-foreground">Aturan tetap</p>
              <p className="mt-1">Minta bicara dengan orang, tanpa janji harga/ketersediaan, dan data sensitif tidak dapat dimatikan.</p>
            </div>
            <Button variant="outline" className="w-full" onClick={() => setRulesOpen(false)}>Selesai</Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function StageEditor({
  stage,
  need,
  catalogue,
  onChange,
  onMoveField,
}: {
  stage: number;
  need: FlowNeed;
  catalogue: FlowPayload['catalog'] | undefined;
  onChange: (updater: (need: FlowNeed) => void) => void;
  onMoveField: (index: number, delta: number) => void;
}) {
  if (stage === 2) {
    return (
      <div className="vn-panel">
        <p className="vn-panel__title">Mengenali kebutuhan</p>
        <Label htmlFor="when-edit">Kalimat yang membuat agen memilih kebutuhan ini</Label>
        <Input
          id="when-edit"
          value={need.when.join(', ')}
          onChange={(event) => onChange((draft) => {
            draft.when = event.target.value.split(',').map((w) => w.trim()).filter(Boolean);
          })}
        />
        <p className="text-xs text-muted-foreground">
          Petunjuk untuk model, bukan kata kunci kaku. Minimal satu contoh.
        </p>
      </div>
    );
  }
  if (stage === 4) {
    return (
      <div className="vn-panel">
        <p className="vn-panel__title">Menindaklanjuti</p>
        <Label htmlFor="action-edit">Yang dilakukan agen</Label>
        <select
          id="action-edit"
          className="vn-select"
          value={need.action}
          onChange={(event) => onChange((draft) => { draft.action = event.target.value as NeedAction; })}
        >
          {(catalogue?.actions || []).map((action) => (
            <option key={action.id} value={action.id}>{action.label}</option>
          ))}
        </select>
        <p className="text-xs text-muted-foreground">
          {catalogue?.actions.find((a) => a.id === need.action)?.desc}
        </p>
        {need.action === 'link' && (
          <>
            <Label htmlFor="link-edit">Tautan yang dikirim</Label>
            <Input
              id="link-edit"
              value={need.link}
              placeholder="https://"
              onChange={(event) => onChange((draft) => { draft.link = event.target.value; })}
            />
            <p className="text-xs text-muted-foreground">
              Tanpa tautan, Terbitkan tertahan sampai tautan diisi.
            </p>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="vn-panel">
      <p className="vn-panel__title">Data yang ditanyakan</p>
      {need.fields.length === 0 && (
        <p className="text-sm text-muted-foreground">
          Kebutuhan ini tidak menanyakan data. Agen langsung menindaklanjuti.
        </p>
      )}
      {need.fields.map((field, index) => (
        <div key={`${field.key}-${index}`} className="vn-fieldrow">
          <div className="flex flex-wrap items-center gap-2">
            <Input
              aria-label={`Nama data ${index + 1}`}
              className="max-w-[180px]"
              value={field.label}
              onChange={(event) => onChange((draft) => { draft.fields[index].label = event.target.value; })}
            />
            <select
              aria-label={`Jenis jawaban ${field.label}`}
              className="vn-select"
              value={field.type}
              onChange={(event) => onChange((draft) => { draft.fields[index].type = event.target.value as FieldType; })}
            >
              {(catalogue?.fieldTypes || []).map((type) => (
                <option key={type.id} value={type.id}>{type.label}</option>
              ))}
            </select>
            <label className="flex items-center gap-2 text-sm">
              <Switch
                checked={field.req}
                onCheckedChange={(checked) => onChange((draft) => { draft.fields[index].req = checked; })}
              />
              Wajib
            </label>
            <div className="ml-auto flex items-center gap-1">
              <Button variant="ghost" size="icon" aria-label="Naikkan urutan" onClick={() => onMoveField(index, -1)}>
                <ArrowUp className="h-4 w-4" />
              </Button>
              <Button variant="ghost" size="icon" aria-label="Turunkan urutan" onClick={() => onMoveField(index, 1)}>
                <ArrowDown className="h-4 w-4" />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Buang data ${field.label}`}
                onClick={() => onChange((draft) => { draft.fields.splice(index, 1); })}
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
          </div>
          <Input
            aria-label={`Kalimat tanya untuk ${field.label}`}
            value={field.ask}
            placeholder="Kalimat yang diucapkan agen"
            onChange={(event) => onChange((draft) => { draft.fields[index].ask = event.target.value; })}
          />
          <div className="flex flex-wrap items-center gap-2">
            {field.type === 'number' && (
              <label className="flex items-center gap-2 text-sm">
                Teruskan ke staf bila lebih dari
                <Input
                  aria-label={`Batas angka ${field.label}`}
                  className="w-20"
                  type="number"
                  value={field.max ?? ''}
                  onChange={(event) => onChange((draft) => {
                    draft.fields[index].max = event.target.value ? Number(event.target.value) : null;
                  })}
                />
              </label>
            )}
            {field.type === 'choice' && (
              <label className="flex flex-1 items-center gap-2 text-sm">
                Pilihan
                <Input
                  aria-label={`Pilihan untuk ${field.label}`}
                  value={(field.options || []).join(', ')}
                  placeholder="Indoor, Outdoor"
                  onChange={(event) => onChange((draft) => {
                    draft.fields[index].options = event.target.value.split(',').map((o) => o.trim()).filter(Boolean);
                  })}
                />
              </label>
            )}
          </div>
        </div>
      ))}
      <Button
        variant="outline"
        size="sm"
        onClick={() => onChange((draft) => {
          const n = draft.fields.length + 1;
          draft.fields.push({ key: `data_${n}`, label: 'Data baru', type: 'text', req: false, ask: '' } as FlowField);
        })}
      >
        <Plus className="mr-2 h-4 w-4" /> Tambah data
      </Button>
    </div>
  );
}
