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
  { id: 'faq', title: 'General questions', opening: 'What time do you open?' },
  { id: 'human', title: 'Ask to speak to a person', opening: 'I want to speak to a person.' },
  { id: 'closed', title: 'Outside business hours', opening: 'I want to book a table for four people tomorrow night.' },
  { id: 'silence', title: 'Customer is silent', opening: '(customer says nothing after the greeting)' },
  { id: 'spam', title: 'Sales call', opening: 'I want to offer a loan promotion for your business.' },
] as const;

const LOCKED_ROWS = [
  { id: 'human', title: 'Ask to speak to a person', desc: 'The agent does not hold the customer back. Their name is recorded and the request is forwarded to staff.' },
  { id: 'noPromise', title: 'No promises on availability or price', desc: 'The agent does not confirm slots, stock, or prices that are not in Knowledge. Your team confirms.' },
  { id: 'privacy', title: 'Sensitive data', desc: 'The agent never asks for card numbers, OTP codes, or passwords.' },
];
const LOCKED_IDS = new Set(LOCKED_ROWS.map((row) => row.id));
const DEFAULT_IDS = new Set<string>(DEFAULT_PATHS.map((path) => path.id));

const SCENARIOS = [
  { id: 'open', label: 'Within business hours' },
  { id: 'closed', label: 'Outside business hours' },
  { id: 'faq', label: 'General questions' },
  { id: 'human', label: 'Ask to speak to a person' },
  { id: 'silence', label: 'Customer is silent' },
  { id: 'spam', label: 'Sales call' },
] as const;
type Scenario = (typeof SCENARIOS)[number]['id'];

const ACTION_LABEL: Record<NeedAction, string> = {
  capture: 'Capture the request',
  handoff: 'Forward to staff',
  link: 'Send a link',
  answer: 'Just answer',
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
      setOpening(firstOn?.when[0] || 'What time do you open?');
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
    return hit ? personaDisplay(hit).short : 'agent';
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
    const tenant = { name: payload?.context.name || 'Your business', greeting: ownGreeting, hours: hoursForSample };
    return { tenant, automations, personaName };
  }, [payload, automations, hoursForSample, personaName, ownGreeting]);

  const activeJourney = useMemo<Journey | null>(() => {
    if (!flow) return null;
    const closed = selectedDefault === 'closed';
    const ctx = {
      tenant: {
        name: payload?.context.name || 'Your business',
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
        ? DEFAULT_PATHS.find((p) => p.id === selectedDefault)?.opening || 'Hello'
        : opening || selectedNeed?.when[0] || 'Hello';
    if (selectedDefault === 'silence') {
      return {
        opening: openingText, turns: [], need: null, phrase: null, fields: [],
        human: false, end: null, text: 'The agent asks once whether the customer is still there, then closes politely.',
        closed: false, trace: [],
      };
    }
    return journey(flow, ctx, openingText);
  }, [flow, opening, payload, selectedDefault, selectedNeed, hoursForSample, automations, personaName, ownGreeting]);

  const stageList: Stage[] = useMemo(() => {
    if (!activeJourney || !flow) return [];
    const ctx = {
      tenant: { name: payload?.context.name || 'Your business', greeting: ownGreeting, hours: hoursForSample },
      personaName,
      automations,
    };
    if (selectedDefault === 'silence') {
      return [
        { n: 1, title: 'Greeting', lines: [{ who: 'agent', text: greetingOf(ctx.tenant, personaName) }] },
        { n: 2, title: 'Recognizing the need', lines: [], skipped: 'No customer speech was recognized.' },
        { n: 3, title: 'Asking for details', lines: [], skipped: 'No details were asked.' },
        {
          n: 4, title: 'Following up',
          lines: [{ who: 'agent', text: 'Are you still there?' }, { who: 'agent', text: 'Okay, I will close the call. Thank you for contacting us.' }],
          outcome: 'Nothing was recorded.',
        },
        { n: 5, title: 'After the call', lines: [], skipped: 'The call was closed without follow-up.' },
      ];
    }
    return buildStages(activeJourney, ctx);
  }, [activeJourney, flow, payload, selectedDefault, hoursForSample, automations, personaName, ownGreeting]);

  const activeStage = stageList[Math.min(activeStep, stageList.length) - 1] ?? stageList[0] ?? null;
  const diagramSteps = stageList.map((stage) => {
    const summary = stage.skipped
      ? 'Skipped: ' + stage.skipped
      : stage.n === 2
        ? selectedNeed?.name || 'Follows the general rules.'
        : stage.n === 3
          ? (selectedNeed?.fields.length ? selectedNeed.fields.length + ' details asked.' : 'No extra details.')
          : stage.n === 4
            ? stage.outcome || stage.lines.at(-1)?.text || 'Follow-up.'
            : stage.lines.at(-1)?.text || 'Call closed.';
    return { n: stage.n, title: stage.title, summary, skipped: stage.skipped };
  });
  const branchConditions = (selectedNeed?.fields || [])
    .filter((field) => field.type === 'number' && field.max != null)
    .map((field) => (field.label || 'Number') + ' is more than ' + field.max);
  const branch = branchConditions.length
    ? { conditions: branchConditions, taken: activeJourney?.fields.some((field) => field.status === 'over') ?? false }
    : undefined;
  const automationChoices = [
    { id: '', label: 'No automation' },
    ...automations.map((item) => ({
      id: item.id,
      label: item.live?.name || item.draft?.name || 'Automation',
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
      : { id, lib: '', on: true, name: 'New need', when: [], fields: [{ key: 'nama', label: 'Name', type: 'text', req: true, ask: 'Who is this under?' }], action: 'capture', link: '', automation: '' };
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
      toast.success(errors ? `Draft saved. ${errors} issues need to be fixed before publishing.` : 'Flow draft saved.');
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
      toast.error(`Fix ${errors.length} issues in Flow checks first.`);
      return;
    }
    setPublishing(true);
    try {
      await saveFlow(flow);
      const { apiFetch } = await import('@/lib/api');
      await apiFetch('/api/agents/me/publish', { method: 'POST' });
      toast.success('Flow published. The agent uses this flow on the next call.');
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
    toast.success('Changes discarded.');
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
    if (!window.confirm('Apply this template? The current list of needs will be replaced.')) return;
    setTemplateBusy(true);
    try {
      await applyTemplate({ template: templateChoice, vertical: payload?.context.vertical });
      await load();
      toast.success('Template applied.');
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
            <RefreshCw className="mr-2 h-4 w-4" /> Reload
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
      <h2 className="sr-only">Agent flow &amp; SOPs</h2>
      <div className="flex shrink-0 flex-wrap items-center gap-1.5" role="group" aria-label="Flow page view">
        <button
          type="button"
          aria-pressed={view === 'langkah'}
          onClick={() => setView('langkah')}
          className={view === 'langkah'
            ? 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--primary))] bg-[hsl(var(--accent))] px-2.5 text-xs font-semibold text-[hsl(var(--accent-foreground))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'
            : 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--border))] px-2.5 text-xs text-muted-foreground hover:bg-[hsl(var(--secondary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'}
        >
          Flow steps
        </button>
        <button
          type="button"
          aria-pressed={view === 'alur'}
          onClick={() => setView('alur')}
          className={view === 'alur'
            ? 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--primary))] bg-[hsl(var(--accent))] px-2.5 text-xs font-semibold text-[hsl(var(--accent-foreground))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'
            : 'inline-flex min-h-9 items-center gap-1.5 rounded-[10px] border border-[hsl(var(--border))] px-2.5 text-xs text-muted-foreground hover:bg-[hsl(var(--secondary))] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2'}
        >
          Conversation flow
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
          aria-label="Close panel"
          className="fixed inset-0 z-40 bg-black/30 xl:hidden"
          onClick={() => setMobilePane(null)}
        />
      ) : null}
      <Workspace className="min-h-0 flex-1">
        <Pane
          label="Agent flow settings"
          testId="alur-settings-pane"
          className={mobilePane === 'settings' ? 'fixed inset-x-3 bottom-3 top-3 z-50 flex xl:static xl:inset-auto xl:z-auto' : 'hidden xl:flex'}
        >
          <PaneHeader
            title="Settings"
            meta={`${flow.needs.length} needs`}
            actions={<Button variant="ghost" size="icon" aria-label="Close settings" className="xl:hidden" onClick={() => setMobilePane(null)}><X className="h-4 w-4" /></Button>}
          />
          <PaneBody className="space-y-4 p-3">
            <section aria-labelledby="needs-heading">
              <div className="flex items-center justify-between px-1 pb-2">
                <h3 id="needs-heading" className="text-xs font-semibold text-[hsl(var(--muted-foreground))]">Needs</h3>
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
                    <span className="truncate">{need.name || 'Untitled need'}</span>
                    <span className="vn-row__hint">{need.on ? ACTION_LABEL[need.action] : 'Inactive'}</span>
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
                    <span className="vn-row__hint">{LOCKED_IDS.has(path.id) ? 'Locked' : 'Default path'}</span>
                  </button>
                ))}
                <div className="my-1 h-px bg-[hsl(var(--border))]" />
                {LOCKED_ROWS.filter((row) => !DEFAULT_IDS.has(row.id)).map((row) => (
                  <div key={row.id} className="vn-row vn-row--locked">
                    <span className="flex items-center gap-2 truncate"><Lock className="h-3.5 w-3.5" aria-hidden /> {row.title}</span>
                    <span className="vn-row__hint">Locked</span>
                  </div>
                ))}
              </div>
              <div className="mt-2 flex gap-1.5">
                <select
                  aria-label="Choose a need preset"
                  className="vn-select h-9 min-w-0 flex-1 text-xs"
                  value={needPreset}
                  onChange={(event) => setNeedPreset(event.target.value)}
                >
                  <option value="">New need</option>
                  {Object.entries(catalogue?.needLibrary || {}).map(([id, preset]) => (
                    <option key={id} value={id}>{preset.name}</option>
                  ))}
                </select>
                <Button variant="outline" size="icon" aria-label="Add need" onClick={addNeed}>
                  <Plus className="h-4 w-4" />
                </Button>
              </div>
            </section>

            <section aria-labelledby="template-heading" className="border-t border-[hsl(var(--border))] pt-4">
              <h3 id="template-heading" className="px-1 pb-2 text-xs font-semibold text-[hsl(var(--muted-foreground))]">Template</h3>
              <select
                aria-label="Flow template"
                className="vn-select h-9"
                value={templateChoice}
                onChange={(event) => setTemplateChoice(event.target.value as FlowTemplate)}
              >
                {(payload.catalog.agentTemplates || []).map((template) => (
                  <option key={template.id} value={template.id}>{template.name}</option>
                ))}
              </select>
              <Button variant="outline" size="sm" className="mt-2 w-full" loading={templateBusy} onClick={() => void installTemplate()}>
                Apply template
              </Button>
            </section>

            <section aria-labelledby="checks-heading" className="border-t border-[hsl(var(--border))] pt-4">
              <div className="flex items-center justify-between px-1 pb-2">
                <h3 id="checks-heading" className="text-xs font-semibold text-[hsl(var(--muted-foreground))]">Flow checks</h3>
                {errors.length > 0 ? <span className="text-xs text-destructive">{errors.length} blocking</span> : <Check className="h-3.5 w-3.5 text-[hsl(var(--brand))]" aria-hidden />}
              </div>
              <div className="space-y-2 px-1">
                {errors.length === 0 && warns.length === 0 ? (
                  <p className="text-xs text-[hsl(var(--muted-foreground))]">No issues.</p>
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
                General rules
              </Button>
            </section>

            <section aria-labelledby="instructions-heading" className="border-t border-[hsl(var(--border))] pt-4">
              <h3 id="instructions-heading" className="px-1 pb-2 text-xs font-semibold text-[hsl(var(--muted-foreground))]">Instructions for the agent</h3>
              <p className="px-1 text-xs leading-relaxed text-[hsl(var(--muted-foreground))]">Built from this flow on the server.</p>
              <Button variant="outline" size="sm" className="mt-2 w-full" onClick={() => void loadInstructions()}>
                {instructionsOpen ? 'Reload instructions' : 'View instructions'}
              </Button>
              {instructionsOpen ? <pre className="vn-pre mt-2 max-h-64 overflow-auto text-[11px]" aria-label="Instructions for the agent">{instructions}</pre> : null}
            </section>
          </PaneBody>
        </Pane>

        <Pane label="Agent flow" testId="alur-main-pane" className={mobilePane ? 'hidden xl:flex' : undefined}>
          <PaneHeader
            title="Voice agent flow"
            meta={selectedNeed?.name || DEFAULT_PATHS.find((path) => path.id === selectedDefault)?.title || 'Sample flow'}
            actions={
              <div className="flex items-center gap-1">
                <span className="vn-chip">{dirty ? 'Draft' : 'Published'}</span>
                <Button variant="ghost" size="icon" aria-label="Open settings" className="xl:hidden" onClick={() => setMobilePane('settings')}><SlidersHorizontal className="h-4 w-4" /></Button>
                <Button variant="ghost" size="icon" aria-label="Open stage details" className="xl:hidden" onClick={() => setMobilePane('inspector')}><PanelRight className="h-4 w-4" /></Button>
              </div>
            }
          />
          <PaneBody className="space-y-4 p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => void load()} aria-label="Reload flow">
                <RefreshCw className="mr-2 h-3.5 w-3.5" /> Reload
              </Button>
              <Button variant="outline" size="sm" onClick={discard} disabled={!dirty}>
                Discard changes
              </Button>
              <Button variant="outline" size="sm" onClick={() => void save()} disabled={!dirty || saving}>
                {saving ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin motion-reduce:animate-none" /> : <Check className="mr-2 h-3.5 w-3.5" />} Save draft
              </Button>
              <Button size="sm" onClick={() => void publish()} disabled={publishing || errors.length > 0}>
                {publishing ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin motion-reduce:animate-none" /> : <Send className="mr-2 h-3.5 w-3.5" />} Publish
              </Button>
            </div>

            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_170px]">
              <div className="space-y-1.5">
                <Label htmlFor="opening">Customer opening line</Label>
                <Input
                  id="opening"
                  value={opening}
                  onChange={(event) => setOpening(event.target.value)}
                  placeholder="I want to rent a villa for three guests starting the day after tomorrow"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="scenario">Scenario</Label>
                <select id="scenario" className="vn-select h-9" value={scenario} onChange={(event) => chooseScenario(event.target.value as Scenario)}>
                  {SCENARIOS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
                </select>
              </div>
            </div>
            <p className="text-xs leading-relaxed text-[hsl(var(--muted-foreground))]" data-testid="alur-evidence">
              This is a sample conversation, not a real call. To try the real model, open <Link className="underline" href="/agents/uji">Test agent</Link>.
              {hoursForSample ? ` Business hours: ${hoursForSample.open}–${hoursForSample.close}.` : ' Business hours are not set; the sample uses 10.00–22.00.'}
            </p>

            <AgentFlowDiagram steps={diagramSteps} active={activeStep} branch={branch} onSelect={setActiveStep} />

            <div className="rounded-xl border border-[hsl(var(--border))] p-4" data-testid="alur-outcome">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold">Sample outcome</h3>
                <span className="vn-chip">{activeJourney ? endLabel(activeJourney.end) : 'Sample'}</span>
              </div>
              {activeJourney?.end === 'request' && selectedNeed ? (
                <div className="vn-ticket mt-3">
                  <p className="vn-ticket__name">{selectedNeed.name}</p>
                  <p className="vn-ticket__need">{activeJourney.fields.filter((field) => field.v).map((field) => field.v).join(', ') || 'No details captured yet'}</p>
                  <span className="vn-ticket__tag">Needs a decision</span>
                </div>
              ) : activeJourney?.end === 'staff' ? (
                <div className="vn-ticket vn-ticket--staff mt-3">
                  <p className="vn-ticket__name">{selectedNeed?.name || 'Customer request'}</p>
                  <p className="vn-ticket__need">Forwarded to staff. Your team is notified.</p>
                  <span className="vn-ticket__tag">Needs staff help</span>
                </div>
              ) : (
                <p className="mt-2 text-sm leading-relaxed text-[hsl(var(--muted-foreground))]">{activeJourney?.text || 'No outcome yet.'}</p>
              )}
            </div>
          </PaneBody>
        </Pane>

        <Pane
          label="Stage details"
          testId="alur-inspector-pane"
          className={mobilePane === 'inspector' ? 'fixed inset-x-3 bottom-3 top-3 z-50 flex xl:static xl:inset-auto xl:z-auto' : 'hidden xl:flex'}
        >
          <PaneHeader
            title="Stage details"
            meta={activeStage?.title}
            actions={<Button variant="ghost" size="icon" aria-label="Close details" className="xl:hidden" onClick={() => setMobilePane(null)}><X className="h-4 w-4" /></Button>}
          />
          <PaneBody className="space-y-3 p-4">
            {!activeStage ? <p className="text-sm text-muted-foreground">Select a stage in the diagram.</p> : null}
            {activeStage?.n === 1 ? (
              <div className="space-y-2">
                <p className="text-sm leading-relaxed">The greeting uses the business name and the persona chosen in Agent settings.</p>
                <p className="text-xs text-muted-foreground">{activeStage.lines[0]?.text}</p>
                <Button variant="outline" size="sm" asChild><Link href="/agents/config">Set the greeting</Link></Button>
              </div>
            ) : null}

            {activeStage?.n === 2 && selectedNeed ? (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-need-name">Need name</Label>
                  <Input id="inspector-need-name" value={selectedNeed.name} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.name = event.target.value; })} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-need-when">Example phrases</Label>
                  <Input id="inspector-need-when" value={selectedNeed.when.join(', ')} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.when = event.target.value.split(',').map((value) => value.trim()).filter(Boolean); })} />
                  <p className="text-xs text-muted-foreground">Separate with commas.</p>
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <Switch checked={selectedNeed.on} onCheckedChange={(checked) => updateNeed(selectedNeed.id, (need) => { need.on = checked; })} /> Active
                </label>
                <Button variant="ghost" size="sm" className="text-destructive" onClick={() => removeNeed(selectedNeed.id)}><Trash2 className="mr-2 h-4 w-4" /> Delete need</Button>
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
                          <p className="truncate text-sm font-medium">{field.label || 'Untitled detail'}</p>
                          <p className="mt-0.5 text-xs text-muted-foreground">{found?.v || field.ask || 'No sample answer yet.'}</p>
                        </div>
                        <span className="shrink-0 text-[11px] text-muted-foreground">{found?.v ? 'Captured' : field.req ? 'Required' : 'Optional'}</span>
                      </li>
                    );
                  })}
                </ul>
                {selectedNeed.fields.length === 0 ? <p className="text-sm text-muted-foreground">This need does not ask for any details.</p> : null}
                <Button variant="outline" size="sm" className="w-full" onClick={() => setOpenEdit(openEdit === 3 ? null : 3)}>
                  {openEdit === 3 ? 'Close detail editor' : 'Edit requested details'}
                </Button>
                {openEdit === 3 ? <StageEditor stage={3} need={selectedNeed} catalogue={catalogue} onChange={(updater) => updateNeed(selectedNeed.id, updater)} onMoveField={(index, delta) => moveField(selectedNeed.id, index, delta)} /> : null}
                <p className="text-xs leading-relaxed text-muted-foreground">Details already mentioned are reused. The agent asks one at a time.</p>
              </div>
            ) : null}

            {activeStage?.n === 4 && selectedNeed ? (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-action">Follow-up</Label>
                  <select id="inspector-action" className="vn-select" value={selectedNeed.action} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.action = event.target.value as NeedAction; })}>
                    {(catalogue?.actions || []).map((action) => <option key={action.id} value={action.id}>{action.label}</option>)}
                  </select>
                  <p className="text-xs text-muted-foreground">{catalogue?.actions.find((action) => action.id === selectedNeed.action)?.desc}</p>
                </div>
                {selectedNeed.action === 'link' ? (
                  <div className="space-y-1.5">
                    <Label htmlFor="inspector-link">Link to send</Label>
                    <Input id="inspector-link" value={selectedNeed.link} placeholder="https://" onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.link = event.target.value; })} />
                  </div>
                ) : null}
              </div>
            ) : null}

            {activeStage?.n === 5 ? (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="inspector-closing">Closing line</Label>
                  <Input id="inspector-closing" value={flow.closing || ''} onChange={(event) => patchFlow((draft) => { draft.closing = event.target.value; })} />
                </div>
                {selectedNeed ? (
                  <div className="space-y-1.5">
                    <Label htmlFor="inspector-automation">Linked automation</Label>
                    <select id="inspector-automation" className="vn-select" value={selectedNeed.automation} onChange={(event) => updateNeed(selectedNeed.id, (need) => { need.automation = event.target.value; })}>
                      {automationChoices.map((item) => <option key={item.id || 'none'} value={item.id}>{item.label}</option>)}
                    </select>
                  </div>
                ) : null}
              </div>
            ) : null}

            {![1, 2, 3, 4, 5].includes(activeStage?.n ?? 0) ? <p className="text-sm text-muted-foreground">Select a stage in the diagram.</p> : null}
            {activeStage && activeStage.n !== 1 && activeStage.n !== 2 && activeStage.lines.length > 0 ? (
              <details className="border-t border-[hsl(var(--border))] pt-3">
                <summary className="cursor-pointer text-sm font-medium text-[hsl(var(--primary))]">Sample conversation</summary>
                <ul className="mt-2 space-y-2">
                  {activeStage.lines.map((line, index) => (
                    <li key={`${line.who}-${index}`} className="text-sm">
                      <strong className="block text-xs text-foreground">{line.who === 'agent' ? 'Agent' : 'Customer'}</strong>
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
            <DialogTitle>General rules</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="rules-hours">Outside business hours</Label>
              <select id="rules-hours" className="vn-select" value={flow.rules.afterHours} onChange={(event) => patchFlow((draft) => { draft.rules.afterHours = event.target.value as Flow['rules']['afterHours']; })}>
                <option value="capture">Record for the team</option>
                <option value="info">Share business hours</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="rules-unsure">When the agent is unsure</Label>
              <select id="rules-unsure" className="vn-select" value={flow.rules.unsure} onChange={(event) => patchFlow((draft) => { draft.rules.unsure = event.target.value as Flow['rules']['unsure']; })}>
                <option value="escalate">Forward to staff</option>
                <option value="reask">Ask again once</option>
              </select>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={flow.rules.faq} onChange={(event) => patchFlow((draft) => { draft.rules.faq = event.target.checked; })} />
              Answer general questions
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={flow.rules.spam} onChange={(event) => patchFlow((draft) => { draft.rules.spam = event.target.checked; })} />
              End sales calls
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={flow.rules.silence} onChange={(event) => patchFlow((draft) => { draft.rules.silence = event.target.checked; })} />
              End the call when the customer is silent
            </label>
            <div className="border-t pt-3 text-xs text-muted-foreground">
              <p className="font-medium text-foreground">Fixed rules</p>
              <p className="mt-1">Speak to a person, no price/availability promises, and sensitive data cannot be turned off.</p>
            </div>
            <Button variant="outline" className="w-full" onClick={() => setRulesOpen(false)}>Done</Button>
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
        <p className="vn-panel__title">Recognizing the need</p>
        <Label htmlFor="when-edit">Sentences that make the agent choose this need</Label>
        <Input
          id="when-edit"
          value={need.when.join(', ')}
          onChange={(event) => onChange((draft) => {
            draft.when = event.target.value.split(',').map((w) => w.trim()).filter(Boolean);
          })}
        />
        <p className="text-xs text-muted-foreground">
          Guidance for the model, not strict keywords. At least one example.
        </p>
      </div>
    );
  }
  if (stage === 4) {
    return (
      <div className="vn-panel">
        <p className="vn-panel__title">Following up</p>
        <Label htmlFor="action-edit">What the agent does</Label>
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
            <Label htmlFor="link-edit">Link to send</Label>
            <Input
              id="link-edit"
              value={need.link}
              placeholder="https://"
              onChange={(event) => onChange((draft) => { draft.link = event.target.value; })}
            />
            <p className="text-xs text-muted-foreground">
              Without a link, Publish stays blocked until the link is filled in.
            </p>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="vn-panel">
      <p className="vn-panel__title">Requested details</p>
      {need.fields.length === 0 && (
        <p className="text-sm text-muted-foreground">
          This need does not ask for details. The agent follows up right away.
        </p>
      )}
      {need.fields.map((field, index) => (
        <div key={`${field.key}-${index}`} className="vn-fieldrow">
          <div className="flex flex-wrap items-center gap-2">
            <Input
              aria-label={`Detail name ${index + 1}`}
              className="max-w-[180px]"
              value={field.label}
              onChange={(event) => onChange((draft) => { draft.fields[index].label = event.target.value; })}
            />
            <select
              aria-label={`Answer type ${field.label}`}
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
              Required
            </label>
            <div className="ml-auto flex items-center gap-1">
              <Button variant="ghost" size="icon" aria-label="Move up" onClick={() => onMoveField(index, -1)}>
                <ArrowUp className="h-4 w-4" />
              </Button>
              <Button variant="ghost" size="icon" aria-label="Move down" onClick={() => onMoveField(index, 1)}>
                <ArrowDown className="h-4 w-4" />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Remove detail ${field.label}`}
                onClick={() => onChange((draft) => { draft.fields.splice(index, 1); })}
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
          </div>
          <Input
            aria-label={`Question wording for ${field.label}`}
            value={field.ask}
            placeholder="What the agent says"
            onChange={(event) => onChange((draft) => { draft.fields[index].ask = event.target.value; })}
          />
          <div className="flex flex-wrap items-center gap-2">
            {field.type === 'number' && (
              <label className="flex items-center gap-2 text-sm">
                Forward to staff if more than
                <Input
                  aria-label={`Numeric limit ${field.label}`}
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
                Options
                <Input
                  aria-label={`Options for ${field.label}`}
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
          draft.fields.push({ key: `data_${n}`, label: 'New detail', type: 'text', req: false, ask: '' } as FlowField);
        })}
      >
        <Plus className="mr-2 h-4 w-4" /> Add detail
      </Button>
    </div>
  );
}
