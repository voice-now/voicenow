'use client';

import { useCallback, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { ProviderStatusPanel } from '@/components/integrations/provider-status-panel';
import { ConfigActions } from '@/components/agents/config/ConfigActions';
import { ConfigDialogs } from '@/components/agents/config/ConfigDialogs';
import { ConfigPromptColumn } from '@/components/agents/config/ConfigPromptColumn';
import {
  ConfigSettingsColumn,
  type AddressRegister,
  type AgentLanguage,
  type CollectKey,
  type VoiceStyle,
} from '@/components/agents/config/ConfigSettingsColumn';
import { ConfigTemplateSection } from '@/components/agents/config/ConfigTemplateSection';
import { useDraftNavGuard } from '@/components/agents/config/use-draft-nav-guard';
import { Skeleton } from '@/components/ui/skeleton';
import { ApiError } from '@/lib/api';
import { randomUuid } from '@/lib/uuid';
import { applyTemplate, fetchFlow, previewInstructions } from '@/lib/flow/api';
import { greetingOf } from '@/lib/flow/journey';
import type { Flow } from '@/lib/flow/types';
import { apiErrorDetail, apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import {
  agentDraftDirty,
  useAgentMe,
  usePatchAgentConfig,
  usePublishAgent,
  useVoices,
  type AgentPatchSection,
} from '@/lib/queries';

/**
 * Agent settings (Run 4b): ElevenLabs' two-column shape with this build's real
 * fields. The left column is what the agent says, the right column is how it
 * sounds and behaves, and one button publishes them together. The behaviour
 * and the API calls are the ones the page already had.
 */
export default function AgentConfigPage() {
  const { t, locale } = useT();
  const c = t.agentConfig;
  const { data: agentMe, isLoading, isError, error, refetch } = useAgentMe();
  const isNoTenant = error instanceof ApiError && error.status === 403;
  const patchMut = usePatchAgentConfig();
  const publishMut = usePublishAgent();
  const voicesQuery = useVoices();
  const voices = voicesQuery.data?.voices ?? [];

  const draft = useMemo(() => (agentMe?.draft ?? {}) as Record<string, any>, [agentMe]);
  const published = useMemo(() => (agentMe?.published ?? {}) as Record<string, any>, [agentMe]);

  const [edits, setEdits] = useState<AgentPatchSection>({});
  const basePersonaId = String(draft.persona_id || published.persona_id || '');
  const [saveErr, setSaveErr] = useState<unknown>(null);

  const voiceDraft = (draft.voice ?? {}) as Record<string, any>;
  const baseVoiceStyle: VoiceStyle =
    voiceDraft.style === 'ramah' || voiceDraft.style === 'profesional' || voiceDraft.style === 'santai'
      ? voiceDraft.style
      : 'ramah';
  const baseVoiceId = String(draft.voice_id ?? voiceDraft.voice_id ?? '');
  const voiceStyle: VoiceStyle = (edits.voice?.style as VoiceStyle | undefined) ?? baseVoiceStyle;
  const voiceId = edits.voice?.voice_id ?? baseVoiceId;
  const draftLang = typeof draft.language === 'string' ? draft.language : '';
  const agentLang: AgentLanguage = edits.language ?? (draftLang === 'id' || draftLang === 'en' ? draftLang : 'auto');
  const draftReg = typeof draft.address_register === 'string' ? draft.address_register : '';
  const addressReg: AddressRegister =
    edits.address_register ??
    (draftReg === 'kak' || draftReg === 'netral' || draftReg === 'bapak_ibu' ? draftReg : 'profesional');
  const model = String(voiceDraft.model ?? draft.model ?? '');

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
    if (edits.voice?.style !== undefined && edits.voice.style !== baseVoiceStyle) return true;
    if (edits.voice?.voice_id !== undefined && edits.voice.voice_id !== baseVoiceId) return true;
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
    return false;
  }, [edits, draft, basePersonaId, baseVoiceStyle, baseVoiceId]);

  const serverDirty = Boolean(agentMe) && (agentMe!.dirty || agentDraftDirty(draft, published));
  const dirty = serverDirty || hasPending;
  const discardMsg = useCallback(() => c.header.discardConfirm, [c.header.discardConfirm]);
  useDraftNavGuard(hasPending, discardMsg);

  const businessVertical = String((agentMe as { vertical?: string })?.vertical || '');
  const businessVerticalLabel =
    (t.common.vertical as unknown as Record<string, string>)[businessVertical] || c.template.businessTypeEmpty;

  const queryClient = useQueryClient();
  const flowQuery = useQuery({ queryKey: ['flow'], queryFn: fetchFlow, staleTime: 30_000 });
  const currentFlow: Flow | null = (flowQuery.data?.draft as Flow | null) ?? null;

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

  const personaVal = edits.persona ?? draft.persona ?? draft.personality ?? '';
  const greetingVal = edits.greeting ?? draft.greeting ?? '';
  const baseCollect = ((draft.rules as Record<string, any> | undefined)?.collect ?? {}) as Record<string, boolean>;
  const collect: Record<CollectKey, boolean> = {
    name: Boolean(edits.rules?.collect?.name ?? baseCollect.name ?? true),
    phone: Boolean(edits.rules?.collect?.phone ?? baseCollect.phone ?? true),
    pax: Boolean(edits.rules?.collect?.pax ?? baseCollect.pax ?? true),
  };
  const voiceLabel = voices.find((voice) => voice.id === voiceId)?.label || basePersonaId;

  function setRules(patch: NonNullable<AgentPatchSection['rules']>) {
    setEdits((previous) => ({
      ...previous,
      rules: {
        ...(previous.rules ?? {}),
        ...patch,
        collect: { ...(previous.rules?.collect ?? {}), ...(patch.collect ?? {}) },
      },
    }));
  }

  function handleDiscard() {
    if (!hasPending) return;
    if (typeof window !== 'undefined' && !window.confirm(c.header.discardConfirm)) return;
    setEdits({});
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

  /** ONB-P1: one "Publish changes" button flushes the local PATCH and publishes. */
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
        if (edits.voice !== undefined) payload.voice = edits.voice;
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

  function startApply() {
    applyRequest.current = randomUuid();
    setApplyErr('');
    setApplyOpen(true);
  }

  return (
    <div className="flex min-h-0 w-full min-w-0 flex-1 flex-col gap-3">
      <ProviderStatusPanel />
      {saveErr ? (
        <div className="panel panel-pad">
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
        <div className="panel panel-pad space-y-3">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-36 w-full" />
        </div>
      ) : isError || !agentMe ? (
        <div className="panel panel-pad space-y-3 text-sm text-muted-foreground">
          <p>{isNoTenant ? c.empty.noTenant : c.empty.loadError}</p>
          {isNoTenant ? (
            <Link
              href="/onboarding"
              className="btn btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:translate-y-px"
            >
              {t.common.shell.createBusiness}
            </Link>
          ) : (
            <button
              type="button"
              className="btn btn--sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-60"
              onClick={() => void refetch()}
            >
              {t.common.actions.refresh}
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="grid w-full min-w-0 gap-3 xl:grid-cols-[minmax(0,1fr)_360px]">
            <ConfigPromptColumn
              persona={personaVal}
              greeting={greetingVal}
              onPersona={(value) => setEdits((previous) => ({ ...previous, persona: value }))}
              onGreeting={(value) => setEdits((previous) => ({ ...previous, greeting: value }))}
            />
            <ConfigSettingsColumn
              previewName={voiceLabel}
              previewGreeting={greetingOf(
                {
                  name: String(agentMe?.name || draft.agent_name || ''),
                  greeting: greetingVal,
                },
                undefined,
                locale === 'en' ? 'en' : 'id',
              )}
              style={voiceStyle}
              onStyle={(value) => setEdits((previous) => ({ ...previous, voice: { ...previous.voice, style: value } }))}
              voices={voices}
              voiceId={voiceId}
              onVoiceId={(value) => {
                if (!value) return;
                setEdits((previous) => ({ ...previous, voice: { ...previous.voice, voice_id: value } }));
              }}
              language={agentLang}
              onLanguage={(value) => setEdits((previous) => ({ ...previous, language: value }))}
              register={addressReg}
              onRegister={(value) => setEdits((previous) => ({ ...previous, address_register: value }))}
              model={model}
              collect={collect}
              onCollect={(key: CollectKey, value: boolean) => setRules({ collect: { [key]: value } })}
            />
          </div>

          <ConfigTemplateSection
            businessVerticalLabel={businessVerticalLabel}
            templateId={applyTemplateId}
            onTemplateId={setApplyTemplateId}
            onApply={startApply}
            applyNotes={applyNotes}
          />

          <ConfigActions
            dirty={dirty}
            hasPending={hasPending}
            publishing={publishMut.isPending || patchMut.isPending}
            instructionsLoading={instructionsLoading}
            onInstructions={() => void handleShowInstructions()}
            onDiscard={handleDiscard}
            onPublish={() => void handlePublish()}
          />
        </>
      )}

      <ConfigDialogs
        applyOpen={applyOpen}
        templateLabel={t.common.agentTemplate[applyTemplateId as keyof typeof t.common.agentTemplate]}
        applyError={applyErr}
        applying={applyTemplateMut.isPending}
        onCancelApply={() => {
          setApplyOpen(false);
          setApplyErr('');
        }}
        onConfirmApply={() => applyTemplateMut.mutate()}
        instructionsOpen={instructionsOpen}
        instructionsText={instructionsText}
        onInstructionsOpenChange={setInstructionsOpen}
      />
    </div>
  );
}
