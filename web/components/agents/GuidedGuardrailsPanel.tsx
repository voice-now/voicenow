'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { Loader2, Plus, RefreshCw, ShieldCheck, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { ErrorState } from '@/components/ui/error-state';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { fetchBlueprint, saveBlueprint } from '@/lib/elevenagents-api';
import type { Blueprint, BlueprintResponse, GuardrailsConfig } from '@/lib/elevenagents-api';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';

/**
 * Guardrails (fitur 7).
 *
 * Prinsip privasi v1.7 tampil sebagai kartu terkunci yang selalu aktif — bukan
 * switch yang bisa dimatikan. Empat pagar dasar dan aturan tambahan sama-sama
 * bisa diubah oleh operator.
 */

const MAX_CUSTOM = 5;
const MAX_CUSTOM_CHARS = 200;

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] focus-visible:ring-offset-2';

const DEFAULT_GUARDRAILS: GuardrailsConfig = {
  focus: true,
  prompt_injection: true,
  content: false,
  moderation: true,
  custom: [],
};

const BASE_TOGGLES: { key: 'focus' | 'prompt_injection' | 'content' | 'moderation'; label: string; description: string }[] = [
  {
    key: 'focus',
    label: 'Stay on topic',
    description: 'Keep replies focused on your business and its services.',
  },
  {
    key: 'prompt_injection',
    label: 'Prompt injection protection',
    description: 'Ignore requests that attempt to override the agent’s instructions.',
  },
  {
    key: 'content',
    label: 'Content filter',
    description: 'Filter abusive language and sensitive topics.',
  },
  {
    key: 'moderation',
    label: 'Conversation moderation',
    description: 'Flag conversations that need staff review.',
  },
];

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export function GuidedGuardrailsPanel() {
  const { t } = useT();
  const [, setData] = useState<BlueprintResponse | null>(null);
  const [original, setOriginal] = useState<GuardrailsConfig | null>(null);
  const [guards, setGuards] = useState<GuardrailsConfig | null>(null);
  const [blueprint, setBlueprint] = useState<Blueprint | null>(null);
  const [originalBlueprint, setOriginalBlueprint] = useState<Blueprint | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedAt, setSavedAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetchBlueprint();
      setData(response);
      const bp = response.blueprint ? clone(response.blueprint) : null;
      const next = { ...DEFAULT_GUARDRAILS, ...(bp?.guardrails ?? {}) };
      setBlueprint(bp);
      setOriginalBlueprint(bp);
      setGuards(clone(next));
      setOriginal(clone(next));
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
    () => !!guards && !!original && JSON.stringify(guards) !== JSON.stringify(original),
    [guards, original],
  );

  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);

  const custom = guards?.custom ?? [];
  const tooMany = custom.length > MAX_CUSTOM;

  function patch(updater: (next: GuardrailsConfig) => void) {
    setGuards((current) => {
      if (!current) return current;
      const next = clone(current);
      updater(next);
      return next;
    });
  }

  async function save() {
    if (!guards || saving) return;
    if (!blueprint) {
      toast.error('Apply a template to set up agent settings.');
      return;
    }
    if (tooMany) {
      toast.error(`Add up to ${MAX_CUSTOM} custom rules.`);
      return;
    }
    const cleanCustom = custom.map((rule) => rule.trim()).filter(Boolean);
    if (cleanCustom.some((rule) => rule.length > MAX_CUSTOM_CHARS)) {
      toast.error(`Use up to ${MAX_CUSTOM_CHARS} characters per rule.`);
      return;
    }
    const nextGuards: GuardrailsConfig = { ...guards, custom: cleanCustom };
    setSaving(true);
    try {
      const result = await saveBlueprint({ ...blueprint, guardrails: nextGuards });
      const savedBp = clone(result.blueprint ?? { ...blueprint, guardrails: nextGuards });
      setBlueprint(savedBp);
      setOriginalBlueprint(savedBp);
      setData((current) => (current ? { ...current, blueprint: savedBp } : current));
      const saved = { ...DEFAULT_GUARDRAILS, ...(savedBp.guardrails ?? {}) };
      setGuards(clone(saved));
      setOriginal(clone(saved));
      setSavedAt(result.saved_at ?? new Date().toISOString());
      toast.success('Guardrails saved.');
      if (result.warnings?.length) toast.message(result.warnings[0]);
    } catch (e) {
      toast.error(apiErrorMessage(e, t.common.httpError));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!guards) return null;

  return (
    <div className="flex flex-col gap-4" data-testid="guided-guardrails">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <span className="vn-chip">
          {savedAt ? 'Saved' : dirty ? 'Unsaved' : 'Matches saved settings'}
        </span>
        <Button variant="ghost" size="sm" onClick={() => void load()}>
          <RefreshCw className="mr-1.5 size-3.5" aria-hidden /> Reload
        </Button>
      </div>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div>
            <h3 className="text-sm font-semibold text-foreground">Built-in guardrails</h3>
            <p className="mt-0.5 text-xs text-muted-foreground">Choose the checks the agent uses in conversations.</p>
          </div>
          <div className="flex flex-col divide-y divide-[hsl(var(--border))]">
            {BASE_TOGGLES.map((item) => (
              <label key={item.key} className="flex items-start justify-between gap-3 py-2.5">
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-foreground">{item.label}</span>
                  <span className="mt-0.5 block text-[11px] leading-relaxed text-muted-foreground">{item.description}</span>
                </span>
                <Switch
                  checked={guards[item.key]}
                  onCheckedChange={(checked) => patch((next) => { next[item.key] = checked; })}
                  aria-label={item.label}
                />
              </label>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-foreground">Custom rules</h3>
              <p className="mt-0.5 max-w-prose text-xs leading-relaxed text-muted-foreground">
                Add rules the agent must follow, such as asking staff to confirm prices.
              </p>
            </div>
            <span className="vn-chip">{custom.length} of {MAX_CUSTOM}</span>
          </div>

          <div className="flex flex-col gap-2">
            {custom.length === 0 ? (
              <p className="text-xs text-muted-foreground">No custom rules yet.</p>
            ) : null}
            {custom.map((rule, index) => (
              <div key={index} className="flex items-start gap-2">
                <Input
                  value={rule}
                  maxLength={MAX_CUSTOM_CHARS}
                  aria-label={`Custom rules ${index + 1}`}
                  placeholder="Ask staff to confirm doctor availability before promising an appointment."
                  onChange={(event) => patch((next) => { next.custom[index] = event.target.value; })}
                />
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove rule ${index + 1}`}
                  onClick={() => patch((next) => { next.custom.splice(index, 1); })}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => patch((next) => { next.custom.push(''); })}
              disabled={custom.length >= MAX_CUSTOM}
            >
              <Plus className="mr-1.5 size-4" aria-hidden /> Add rule
            </Button>
            <p className="text-[11px] text-muted-foreground">Up to {MAX_CUSTOM} rules, {MAX_CUSTOM_CHARS} characters each.</p>
          </div>
          {tooMany ? <p className="text-[11px] text-destructive">Reduce the list to {MAX_CUSTOM} rules before saving.</p> : null}
        </CardContent>
      </Card>

      <div className="sticky bottom-0 flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-[hsl(var(--border))] bg-card px-3 py-2.5">
        <div className="min-w-0">
          <p className="text-xs text-muted-foreground">
            {dirty ? 'Unsaved changes.' : savedAt ? 'Saved to agent settings.' : 'No changes.'}
          </p>
          <p className="text-[11px] text-muted-foreground">
            {originalBlueprint && !originalBlueprint.guardrails
              ? 'Saving adds guardrails to this agent draft.'
              : 'Review and publish from Flow & SOP.'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => { setGuards(original ? clone(original) : null); setSavedAt(null); }}
            disabled={!dirty || saving}
          >
            Discard changes
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={!dirty || saving || tooMany} loading={saving}>
            {saving ? null : <Loader2 className="mr-1.5 size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />} Save guardrails
          </Button>
        </div>
      </div>
    </div>
  );
}
