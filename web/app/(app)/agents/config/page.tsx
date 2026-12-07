'use client';

import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Check, Volume2 } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { toast } from 'sonner';
import { ProviderStatusPanel } from '@/components/integrations/provider-status-panel';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { ApiError } from '@/lib/api';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { applyTemplate, fetchFlow, previewInstructions } from '@/lib/flow/api';
import { greetingOf } from '@/lib/flow/journey';
import type { Flow } from '@/lib/flow/types';
import { apiErrorDetail, apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import {
  agentDraftDirty,
  useAgentMe,
  usePatchAgentConfig,
  usePersonas,
  usePublishAgent,
  useQuota,
  type AgentPatchSection,
  type Persona,
} from '@/lib/queries';
import { planHas } from '@/lib/d24';
import {
  effectivePersonaId,
  findPersona,
  personaAccent,
  personaDisplay,
  recommendedPersonas,
} from '@/lib/persona-cards';
import { PersonaAvatar } from '@/components/admin/PersonaAvatar';
import { cn } from '@/lib/utils';

function selectCls(extra?: string) {
  return cn(
    'flex h-10 w-full items-center rounded-[var(--radius-sm)] border border-[hsl(var(--border))] bg-[hsl(var(--surface))] px-3 text-[13px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))]',
    extra,
  );
}

function fieldLabelCls() {
  return 'mb-1.5 block text-[13px] font-semibold';
}

function helperCls() {
  return 'mt-1 block text-xs text-muted-foreground';
}

/**
 * FUP-01 — guard navigasi saat ada perubahan lokal yang belum diterbitkan.
 */
function useDraftNavGuard(active: boolean, message: () => string) {
  const router = useRouter();
  const msgRef = useRef(message);
  useEffect(() => {
    msgRef.current = message;
  }, [message]);
  const pushedRef = useRef(false);
  const mountedRef = useRef(true);
  const pendingBacksRef = useRef(0);
  const pendingNavRef = useRef<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!active || typeof window === 'undefined') {
      if (typeof window !== 'undefined' && pushedRef.current) {
        pushedRef.current = false;
        const st = window.history.state as { vnDraftGuard?: unknown } | null;
        if (st && st.vnDraftGuard && pendingBacksRef.current === 0) {
          pendingBacksRef.current += 1;
          window.history.back();
        }
      }
      return;
    }
    const existing = window.history.state as { vnDraftGuard?: unknown } | null;
    if (existing && existing.vnDraftGuard) {
      pushedRef.current = true;
    } else if (!pushedRef.current) {
      pushedRef.current = true;
      window.history.pushState({ vnDraftGuard: true }, '');
    }
    const onPop = () => {
      if (pendingBacksRef.current > 0) {
        pendingBacksRef.current -= 1;
        const nav = pendingNavRef.current;
        pendingNavRef.current = null;
        if (nav) {
          router.push(nav);
          return;
        }
        const st = window.history.state as { vnDraftGuard?: unknown } | null;
        if (!(st && st.vnDraftGuard)) {
          pushedRef.current = true;
          window.history.pushState({ vnDraftGuard: true }, '');
        }
        return;
      }
      const st = window.history.state as { vnDraftGuard?: unknown } | null;
      if (st && st.vnDraftGuard) {
        pushedRef.current = true;
        return;
      }
      if (window.confirm(msgRef.current())) {
        pushedRef.current = false;
        pendingBacksRef.current += 1;
        window.history.back();
      } else if (!pushedRef.current && pendingBacksRef.current === 0) {
        pushedRef.current = true;
        window.history.pushState({ vnDraftGuard: true }, '');
      }
    };
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const el = e.target as HTMLElement | null;
      const a = el?.closest?.('a[href]') as HTMLAnchorElement | null | undefined;
      if (!a || a.target === '_blank' || a.hasAttribute('download')) return;
      const href = a.getAttribute('href') ?? '';
      if (!href || href.startsWith('#') || /^(https?:|mailto:|tel:)/.test(href)) return;
      e.preventDefault();
      e.stopPropagation();
      if (!window.confirm(msgRef.current())) return;
      if (pushedRef.current && pendingBacksRef.current === 0) {
        pushedRef.current = false;
        pendingBacksRef.current += 1;
        pendingNavRef.current = href;
        window.history.back();
      } else {
        router.push(href);
      }
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    document.addEventListener('click', onClick, true);
    window.addEventListener('popstate', onPop);
    return () => {
      window.removeEventListener('beforeunload', onBeforeUnload);
      document.removeEventListener('click', onClick, true);
      window.removeEventListener('popstate', onPop);
      if (mountedRef.current) {
        if (pushedRef.current) {
          pushedRef.current = false;
          if (pendingBacksRef.current === 0) {
            pendingBacksRef.current += 1;
            window.history.back();
          }
        }
      } else {
        pushedRef.current = false;
      }
    };
  }, [active, router]);
}

export default function AgentConfigPage() {
  const { locale, t } = useT();
  const en = locale === 'en';
  const c = t.agentConfig;
  const { data: agentMe, isLoading, isError, error, refetch } = useAgentMe();
  const isNoTenant = error instanceof ApiError && error.status === 403;
  const { data: personasResp, isError: personasError } = usePersonas();
  const personas = useMemo<Persona[]>(() => personasResp?.personas ?? [], [personasResp]);
  const { data: quota } = useQuota();
  const planCode = quota?.plan_code || '';
  const patchMut = usePatchAgentConfig();
  const publishMut = usePublishAgent();

  const draft = useMemo(() => (agentMe?.draft ?? {}) as Record<string, any>, [agentMe]);
  const published = useMemo(() => (agentMe?.published ?? {}) as Record<string, any>, [agentMe]);
  const workflow = useMemo(() => (agentMe?.workflow ?? {}) as Record<string, any>, [agentMe]);

  const [edits, setEdits] = useState<AgentPatchSection>({});
  const basePersonaId = effectivePersonaId(draft, published);
  const [saveErr, setSaveErr] = useState<unknown>(null);

  const hasPending = useMemo(() => {
    if (edits.persona_id !== undefined && (edits.persona_id || '') !== basePersonaId) return true;
    const normLang = draft.language === 'id' || draft.language === 'en' ? draft.language : 'auto';
    if (edits.language !== undefined && edits.language !== normLang) return true;
    const normReg =
      draft.address_register === 'kak' ||
      draft.address_register === 'netral' ||
      draft.address_register === 'bapak_ibu'
        ? draft.address_register
        : 'profesional';
    if (edits.address_register !== undefined && edits.address_register !== normReg) return true;
    if (edits.persona !== undefined && edits.persona !== (draft.persona ?? draft.personality ?? '')) return true;
    if (edits.greeting !== undefined && edits.greeting !== (draft.greeting ?? '')) return true;
    if (edits.rules && Object.keys(edits.rules).length > 0) {
      const base = (draft.rules ?? {}) as Record<string, unknown>;
      const merged = {
        ...base,
        ...edits.rules,
        collect: {
          ...((base.collect as Record<string, unknown> | undefined) ?? {}),
          ...(edits.rules.collect ?? {}),
        },
      };
      if (agentDraftDirty(merged, base)) return true;
    }
    if (edits.workflow && Object.keys(edits.workflow).length > 0) {
      if (agentDraftDirty({ ...workflow, ...edits.workflow }, workflow)) return true;
    }
    return false;
  }, [edits, draft, workflow, basePersonaId]);

  const serverDirty = Boolean(agentMe) && (agentMe!.dirty || agentDraftDirty(draft, published));
  const discardMsg = useCallback(() => c.header.discardConfirm, [c.header.discardConfirm]);
  useDraftNavGuard(hasPending, discardMsg);

  function handleDiscard() {
    if (!hasPending) return;
    if (typeof window !== 'undefined' && !window.confirm(c.header.discardConfirm)) return;
    setEdits({});
  }
  const dirty = serverDirty || hasPending;

  const selectedPersonaId = edits.persona_id ?? basePersonaId;
  const selectedPersona = findPersona(personas, selectedPersonaId);
  const tenantVertical = String(draft.vertical || (agentMe as { vertical?: string })?.vertical || 'villa');
  const businessVertical = String((agentMe as { vertical?: string })?.vertical || '');
  const businessVerticalLabel =
    (t.common.vertical as unknown as Record<string, string>)[businessVertical] || c.template.businessTypeEmpty;
  const personaShortlist = useMemo(
    () => recommendedPersonas(personas, tenantVertical, selectedPersonaId),
    [personas, tenantVertical, selectedPersonaId],
  );
  const [showAllPersonas, setShowAllPersonas] = useState(false);

  const queryClient = useQueryClient();
  const flowQuery = useQuery({ queryKey: ['flow'], queryFn: fetchFlow, staleTime: 30_000 });
  const currentFlow: Flow | null = (flowQuery.data?.draft as Flow | null) ?? null;
  const kbBasic = (draft.kb_basic ?? {}) as Record<string, unknown>;
  const kbServices = (kbBasic.services ?? draft.services ?? []) as unknown;
  const kbDocs = Number((draft.knowledge as Record<string, unknown> | undefined)?.documentCount ?? draft.documentCount ?? 0);
  const flowCtx = flowQuery.data?.context;
  const sum = c.rail.summary;
  const summaryRows: Array<[string, string]> = [
    [sum.voice, selectedPersona
      ? [personaDisplay(selectedPersona).short, selectedPersona.voice_label || selectedPersona.voice_id]
          .filter(Boolean)
          .join(' · ')
      : sum.none],
    [sum.template, currentFlow ? t.common.agentTemplate[currentFlow.template] ?? currentFlow.template : sum.none],
    [sum.needs, currentFlow ? sum.needsCount.replace('{n}', String(currentFlow.needs.filter((n) => n.on).length)) : sum.none],
    [sum.hours, kbBasic.business_hours ? String(kbBasic.business_hours) : sum.notSet],
    [sum.services, sum.servicesCount.replace('{n}', String(Array.isArray(kbServices) ? kbServices.length : 0))],
    [sum.docs, sum.docsCount.replace('{n}', String(Number.isFinite(kbDocs) ? kbDocs : 0))],
    [sum.escalation, flowCtx?.admin_channel_ready ? (flowCtx.admin_channel === 'whatsapp' ? 'WhatsApp' : 'Email') : sum.none],
  ];

  const [instructionsOpen, setInstructionsOpen] = useState(false);
  const [instructionsText, setInstructionsText] = useState('');
  const [instructionsLoading, setInstructionsLoading] = useState(false);
  const [applyOpen, setApplyOpen] = useState(false);
  const [applyTemplateId, setApplyTemplateId] = useState<string>('receptionist');
  const [applyErr, setApplyErr] = useState('');
  const [applyNotes, setApplyNotes] = useState<string[]>([]);
  const applyRequest = useRef('');
  const applyTemplateMut = useMutation({
    mutationFn: async () => {
      return applyTemplate({
        template: applyTemplateId,
        replace_existing: true,
        request_id: applyRequest.current,
        vertical: businessVertical,
      });
    },
    onSuccess: async (result) => {
      setApplyOpen(false);
      setApplyErr('');
      setApplyNotes(result.notes);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['flow'] }),
        queryClient.invalidateQueries({ queryKey: ['agent-me'] }),
      ]);
      await flowQuery.refetch();
    },
    onError: (err) => setApplyErr(apiErrorMessage(err, t.common.httpError)),
  });

  const shownPersonas = showAllPersonas || personaShortlist.length === 0 ? personas : personaShortlist;
  const personaVal = edits.persona ?? draft.persona ?? draft.personality ?? '';
  const greetingVal = edits.greeting ?? draft.greeting ?? '';

  const draftLang = typeof draft.language === 'string' ? draft.language : '';
  const agentLang: 'id' | 'en' | 'auto' =
    edits.language ?? (draftLang === 'id' || draftLang === 'en' ? draftLang : 'auto');

  const draftReg = typeof draft.address_register === 'string' ? draft.address_register : '';
  const addressReg: 'kak' | 'netral' | 'profesional' | 'bapak_ibu' =
    edits.address_register ??
    (draftReg === 'kak' || draftReg === 'netral' || draftReg === 'bapak_ibu' ? draftReg : 'profesional');

  function setPersonaId(id: string) {
    setEdits((p) => ({ ...p, persona_id: id }));
  }

  function setRules(patch: NonNullable<AgentPatchSection['rules']>) {
    setEdits((p) => ({
      ...p,
      rules: { ...(p.rules ?? {}), ...patch, collect: { ...(p.rules?.collect ?? {}), ...(patch.collect ?? {}) } },
    }));
  }

  async function handleShowInstructions() {
    if (instructionsLoading) return;
    setInstructionsLoading(true);
    setInstructionsOpen(true);
    try {
      const result = await previewInstructions(currentFlow);
      setInstructionsText(result.instructions || c.footer.instructionsEmpty);
    } catch (err) {
      setInstructionsText(apiErrorMessage(err, t.common.httpError));
    } finally {
      setInstructionsLoading(false);
    }
  }

  /** ONB-P1: satu tombol "Terbitkan perubahan" melakukan flush PATCH + publish sekaligus. */
  async function handlePublish() {
    setSaveErr(null);
    try {
      if (hasPending) {
        const payload: AgentPatchSection = {};
        if (edits.persona_id !== undefined) payload.persona_id = edits.persona_id;
        if (edits.language !== undefined) payload.language = edits.language;
        if (edits.address_register !== undefined) payload.address_register = edits.address_register;
        if (edits.persona !== undefined) payload.persona = edits.persona;
        if (edits.greeting !== undefined) payload.greeting = edits.greeting;
        if (edits.rules && Object.keys(edits.rules).length > 0)
          payload.rules = edits.rules as AgentPatchSection['rules'];
        await patchMut.mutateAsync(payload);
      }
      await publishMut.mutateAsync();
      setEdits({});
      toast.success(c.toast.published);
    } catch (e: unknown) {
      setSaveErr(e);
      toast.error(e instanceof ApiError && e.status === 422 ? c.toast.rejected422 : c.toast.publishFailed);
    }
  }

  const baseCollect = ((draft.rules as Record<string, any> | undefined)?.collect ?? {}) as Record<string, boolean>;
  const canCollect = planHas(planCode, 'dataCollection');
  const collectRows: Array<['name' | 'phone' | 'pax', string]> = [
    ['name', c.features.collectName],
    ['phone', c.features.collectPhone],
    ['pax', c.features.collectPax],
  ];

  return (
    <div className="space-y-4">
    <ProviderStatusPanel />
    <div className="studio-split--wide">
      <section className="panel min-w-0">
        <div className="panel-head" data-testid="config-header">
          <h2 className="panel-title">{en ? 'Agent identity and greeting' : 'Identitas dan sapaan agen'}</h2>
          {dirty ? (
            <span className="pill shrink-0" data-tone="warning" data-testid="dirty-badge">
              {c.header.dirty}
            </span>
          ) : null}
        </div>

        {saveErr ? (
          <div className="panel-pad pb-0">
            <p
              data-testid="config-error"
              role="alert"
              className="rounded-[var(--radius-sm)] border border-[hsl(var(--danger)/0.3)] bg-[hsl(var(--danger-soft))] px-3 py-2 text-[13px] text-[hsl(var(--danger))]"
            >
              {apiErrorMessage(saveErr, t.common.httpError)}
              {apiErrorDetail(saveErr) ? (
                <span className="mt-0.5 block text-xs opacity-80">
                  {t.common.httpError.detailLabel}: {apiErrorDetail(saveErr)}
                </span>
              ) : null}
            </p>
          </div>
        ) : null}

        {isLoading ? (
          <div className="panel-pad space-y-3">
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-36 w-full" />
          </div>
        ) : isError || !agentMe ? (
          <div className="panel-pad text-sm text-muted-foreground space-y-3">
            <p>{isNoTenant ? c.empty.noTenant : c.empty.loadError}</p>
            {isNoTenant ? (
              <Link href="/onboarding" className="btn btn--sm">{t.common.shell.createBusiness}</Link>
            ) : (
              <button type="button" className="btn btn--sm" onClick={() => void refetch()}>
                {t.common.actions.refresh}
              </button>
            )}
          </div>
        ) : (
          <div className="panel-pad space-y-5">
            <div>
              <label className={fieldLabelCls()} htmlFor="greeting">{c.prompt.greeting}</label>
              <Textarea
                id="greeting"
                data-testid="greeting-input"
                rows={3}
                value={greetingVal}
                onChange={(e) => setEdits((p) => ({ ...p, greeting: e.target.value }))}
                placeholder={c.prompt.greetingPlaceholder}
                maxLength={2000}
              />
            </div>

            <div>
              <label className={fieldLabelCls()} htmlFor="persona">{c.prompt.persona}</label>
              <Textarea
                id="persona"
                data-testid="persona-input"
                rows={3}
                value={personaVal}
                onChange={(e) => setEdits((p) => ({ ...p, persona: e.target.value }))}
                placeholder={c.prompt.personaPlaceholder}
                maxLength={4000}
              />
            </div>

            <div className="set-grid">
              <div className="set-field">
                <label className="set-label" htmlFor="agent-language">{c.voice.activeLanguage}</label>
                <select
                  id="agent-language"
                  data-testid="agent-language"
                  className={selectCls()}
                  value={agentLang}
                  onChange={(e) => setEdits((p) => ({ ...p, language: e.target.value as 'id' | 'en' | 'auto' }))}
                >
                  {(['id', 'en', 'auto'] as const).map((l) => (
                    <option key={l} value={l}>{c.voice.languageOptions[l]}</option>
                  ))}
                </select>
              </div>

              <div className="set-field">
                <label className="set-label" htmlFor="agent-register">{c.voice.registerLabel}</label>
                <select
                  id="agent-register"
                  data-testid="agent-register"
                  className={selectCls()}
                  value={addressReg}
                  onChange={(e) => setEdits((p) => ({ ...p, address_register: e.target.value as 'kak' | 'netral' | 'profesional' | 'bapak_ibu' }))}
                >
                  {(['kak', 'netral', 'profesional', 'bapak_ibu'] as const).map((reg) => (
                    <option key={reg} value={reg}>{c.voice.registers[reg]}</option>
                  ))}
                </select>
              </div>
            </div>

            {personas.length > 0 ? (
              <div data-testid="persona-config-picker" className="border-t border-[hsl(var(--hairline))] pt-4 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-[13px] font-semibold">{c.voice.personaTitle}</p>
                  <Link href="/agents/suara" className="btn btn--quiet btn--sm">
                    <Volume2 className="size-3.5" aria-hidden />
                    {en ? 'Voices & queue' : 'Pilih suara'}
                  </Link>
                </div>

                <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {shownPersonas.map((p) => {
                    const selected = selectedPersonaId === p.id;
                    const disp = personaDisplay(p);
                    return (
                      <div
                        key={p.id}
                        data-testid={`persona-config-card-${p.slug}`}
                        className={cn(
                          'relative rounded-[var(--radius-sm)] border p-2.5 text-left transition-colors focus-within:ring-2 focus-within:ring-[hsl(var(--ring))]',
                          selected
                            ? 'border-[hsl(var(--primary))] bg-[hsl(var(--primary-soft)/0.35)]'
                            : 'border-[hsl(var(--border))] hover:border-[hsl(var(--primary)/0.4)]',
                        )}
                      >
                        <button
                          type="button"
                          data-testid={`persona-config-select-${p.slug}`}
                          aria-pressed={selected}
                          onClick={() => setPersonaId(p.id)}
                          className="flex w-full items-center gap-2.5 pr-6 text-left"
                        >
                          <PersonaAvatar avatarKey={p.avatar_key} avatarPath={p.avatar_path} name={p.name} size={40} allowLegacyPhoto />
                          <span className="min-w-0 flex-1">
                            <span className={cn('block truncate text-[13px] font-semibold leading-tight', selected && 'text-[hsl(var(--primary))]')}>
                              {disp.short}
                            </span>
                            <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">{disp.role}</span>
                            <span className="mt-0.5 inline-block text-[10px] text-muted-foreground">
                              {personaAccent(p, 'Aksen Indonesia', 'Aksen Inggris')}
                            </span>
                          </span>
                        </button>
                        <span
                          aria-hidden
                          className={cn(
                            'pointer-events-none absolute right-2.5 top-2.5 flex size-4 items-center justify-center rounded-full border',
                            selected
                              ? 'border-[hsl(var(--primary))] bg-[hsl(var(--primary))] text-[hsl(var(--primary-foreground))]'
                              : 'border-[hsl(var(--border))] bg-transparent text-transparent',
                          )}
                        >
                          <Check className="size-2.5" strokeWidth={3} />
                        </span>
                        {selected ? (
                          <span data-testid={`persona-config-selected-${p.slug}`} className="sr-only">
                            {c.voice.personaSelected}
                          </span>
                        ) : null}
                      </div>
                    );
                  })}
                </div>

                {!showAllPersonas && personas.length > personaShortlist.length ? (
                  <button
                    type="button"
                    data-testid="persona-config-show-all"
                    aria-expanded="false"
                    onClick={() => setShowAllPersonas(true)}
                    className="text-xs font-medium text-primary hover:underline"
                  >
                    {c.voice.showAll.replace('{n}', String(personas.length))}
                  </button>
                ) : null}
                {showAllPersonas ? (
                  <button
                    type="button"
                    data-testid="persona-config-show-rec"
                    aria-expanded="true"
                    onClick={() => setShowAllPersonas(false)}
                    className="text-xs font-medium text-primary hover:underline"
                  >
                    {c.voice.showRec}
                  </button>
                ) : null}
              </div>
            ) : (
              <div className="border-t border-[hsl(var(--hairline))] pt-4">
                <p className="text-[13px] font-semibold">{c.voice.personaTitle}</p>
                <p data-testid="persona-config-empty" className={helperCls()}>
                  {personasError ? c.voice.personaLoadFailed : c.voice.personaNone}
                </p>
              </div>
            )}

            <div data-testid="agent-data-collection" className="border-t border-[hsl(var(--hairline))] pt-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[13px] font-semibold">{c.features.collectTitle}</p>
                {!canCollect ? (
                  <Link href="/pricing" className="text-xs font-medium text-primary hover:underline" data-testid="collect-gate">
                    {en ? 'Pro & Business' : 'Mulai paket Pro'}
                  </Link>
                ) : null}
              </div>
              <div className="divide-y divide-[hsl(var(--hairline))] border-y border-[hsl(var(--hairline))]">
                {collectRows.map(([key, label]) => {
                  const value = edits.rules?.collect?.[key] ?? baseCollect[key] ?? true;
                  return (
                    <div key={key} className="flex items-center justify-between gap-3 py-2 text-[13px]">
                      <span>{label}</span>
                      <Switch
                        checked={Boolean(value)}
                        disabled={!canCollect}
                        aria-label={label}
                        data-testid={`collect-${key}`}
                        onCheckedChange={(next) => setRules({ collect: { [key]: next } })}
                      />
                    </div>
                  );
                })}
              </div>
            </div>

            <details className="border-t border-[hsl(var(--hairline))] pt-3">
              <summary className="cursor-pointer text-[13px] font-medium text-muted-foreground hover:text-foreground">
                {en ? 'Flow template & business category' : 'Template alur & kategori bisnis'}
              </summary>
              <div className="mt-3 space-y-3">
                <div className="set-row">
                  <div>
                    <p className="set-row__label">{c.template.businessTypeLabel}</p>
                    <p className="set-row__desc">{businessVerticalLabel}</p>
                  </div>
                  <Link href="/settings" className="btn btn--sm">{c.template.changeBusinessType}</Link>
                </div>

                <div className="well space-y-2">
                  <p className="text-[13px] font-medium">{c.template.applyTitle}</p>
                  <p className="text-xs text-muted-foreground">{c.template.applyBody}</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      data-testid="apply-template-select"
                      className={selectCls('sm:w-52')}
                      value={applyTemplateId}
                      onChange={(e) => setApplyTemplateId(e.target.value)}
                      aria-label={c.template.applyTitle}
                    >
                      {(['receptionist', 'support', 'sales', 'blank'] as const).map((id) => (
                        <option key={id} value={id}>{t.common.agentTemplate[id]}</option>
                      ))}
                    </select>
                    <Button
                      size="sm"
                      onClick={() => {
                        applyRequest.current = crypto.randomUUID();
                        setApplyErr('');
                        setApplyOpen(true);
                      }}
                    >
                      {c.template.applyCta}
                    </Button>
                  </div>
                  {applyNotes.length > 0 ? (
                    <div role="status" className="pt-2 space-y-1 text-xs">
                      <ul className="list-disc pl-5">{applyNotes.map((note) => <li key={note}>{note}</li>)}</ul>
                      <Link className="font-medium underline" href="/automations">{t.dashboard.automationReview.cta}</Link>
                    </div>
                  ) : null}
                </div>
              </div>
            </details>
          </div>
        )}
      </section>

      <aside className="panel panel-pad min-w-0 space-y-4" aria-label={c.rail.aria}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="panel-title">{c.rail.preview.title}</h2>
          <span className="pill" data-tone={dirty ? 'warning' : 'success'}>
            {hasPending ? (en ? 'Unsaved draft' : 'Draf berubah') : serverDirty ? (en ? 'Unpublished' : 'Belum terbit') : (en ? 'Synced' : 'Sinkron')}
          </span>
        </div>

        <div className="well space-y-1.5">
          <p className="text-xs font-medium text-muted-foreground">
            {selectedPersona
              ? `${personaDisplay(selectedPersona).short}${selectedPersona.voice_label || selectedPersona.voice_id ? ` · ${selectedPersona.voice_label || selectedPersona.voice_id}` : ''}`
              : c.greet.noPersona}
          </p>
          <blockquote
            className="text-sm leading-relaxed text-foreground"
            data-testid="rail-live-preview"
          >
            {greetingOf(
              { name: String(agentMe?.name || draft.agent_name || ''), greeting: greetingVal },
              selectedPersona ? personaDisplay(selectedPersona).short : undefined,
            )}
          </blockquote>
        </div>

        <div className="border-t border-[hsl(var(--hairline))] pt-3 space-y-2.5">
          <h3 className="text-xs font-semibold text-muted-foreground">
            {c.rail.summary.title}
          </h3>
          <dl className="kv">
            {summaryRows.map(([label, value]) => (
              <Fragment key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </Fragment>
            ))}
          </dl>
        </div>

        <div className="border-t border-[hsl(var(--hairline))] pt-3 flex flex-wrap gap-2">
          <Link href="/agents/uji" className="btn btn--sm">{c.rail.before.cta}</Link>
          <Link href="/knowledge" className="btn btn--quiet btn--sm">{c.rail.summary.editKnowledge}</Link>
          <Link href="/agents/alur" className="btn btn--quiet btn--sm">{c.handle.openFlow}</Link>
        </div>
      </aside>
    </div>

      <div className="sticky bottom-0 z-10 mt-1 rounded-[var(--radius-md)] border border-[hsl(var(--border))] bg-[hsl(var(--surface)/0.96)] px-4 py-2.5 backdrop-blur">
        <div className="flex flex-wrap items-center justify-end gap-2 sm:pr-14">
          {dirty ? <p className="mr-auto text-xs text-muted-foreground">{c.header.dirty}</p> : null}
          <button
            type="button"
            className="btn btn--sm"
            onClick={handleShowInstructions}
            disabled={instructionsLoading}
            data-testid="see-instructions-btn"
          >
            {instructionsLoading ? t.common.state.loading : c.footer.seeInstructions}
          </button>
          {hasPending ? (
            <button
              type="button"
              data-testid="discard-btn"
              className="btn btn--quiet btn--sm"
              onClick={handleDiscard}
            >
              {c.header.discard}
            </button>
          ) : null}
          <button
            type="button"
            className="btn btn--primary btn--sm"
            onClick={handlePublish}
            disabled={publishMut.isPending || patchMut.isPending}
            data-testid="publish-btn"
          >
            {publishMut.isPending || patchMut.isPending ? c.header.publishing : c.header.publish}
          </button>
        </div>
      </div>

      <Dialog
        open={applyOpen}
        onOpenChange={(open) => {
          if (open || applyTemplateMut.isPending) return;
          setApplyOpen(false);
          setApplyErr('');
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{c.template.applyConfirmTitle}</DialogTitle>
            <DialogDescription className="sr-only">{c.template.applyConfirmBody}</DialogDescription>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">{c.template.applyConfirmBody}</p>
          <p className="mt-2 text-sm font-medium">
            {t.common.agentTemplate[applyTemplateId as keyof typeof t.common.agentTemplate]}
          </p>
          {applyErr ? <p role="alert" className="mt-3 text-sm text-destructive">{applyErr}</p> : null}
          <DialogFooter className="gap-2">
            <Button variant="outline" className="min-h-11" disabled={applyTemplateMut.isPending} onClick={() => { setApplyOpen(false); setApplyErr(''); }}>
              {c.template.applyConfirmCancel}
            </Button>
            <Button variant="destructive" className="min-h-11" loading={applyTemplateMut.isPending} onClick={() => applyTemplateMut.mutate()}>
              {c.template.applyConfirmOk}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={instructionsOpen} onOpenChange={setInstructionsOpen}>
        <DialogContent className="sm:max-w-[720px]">
          <DialogHeader>
            <DialogTitle>{c.footer.instructionsTitle}</DialogTitle>
            <DialogDescription className="sr-only">{c.footer.instructionsTitle}</DialogDescription>
          </DialogHeader>
          <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-lg border border-[hsl(var(--border))] bg-[hsl(var(--muted))] p-3 text-[12px] leading-relaxed">
            {instructionsText}
          </pre>
        </DialogContent>
      </Dialog>
    </div>
  );
}
