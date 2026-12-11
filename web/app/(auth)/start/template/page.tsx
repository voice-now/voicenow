'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Headphones, Phone, ShoppingBag, SquareDashed } from 'lucide-react';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { usePrelaunch } from '@/components/prelaunch-state';
import { StartDraftNotice, useStartDraft } from '@/components/start/start-draft';
import { StartShell } from '@/components/start/start-shell';
import { ApiError } from '@/lib/api';
import { applyOnboardingTemplate, fetchFlow } from '@/lib/flow/api';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

const icons = { receptionist: Phone, support: Headphones, sales: ShoppingBag, blank: SquareDashed };

export default function StartTemplatePage() {
  const { t, locale } = useT();
  const router = useRouter();
  const prelaunch = usePrelaunch();
  const draft = useStartDraft(!prelaunch);
  const [flow, setFlow] = useState<Awaited<ReturnType<typeof fetchFlow>> | null>(null);
  const [catalogStatus, setCatalogStatus] = useState<'loading' | 'failed' | 'ready'>('loading');
  const [attempt, setAttempt] = useState(0);
  const [choice, setChoice] = useState('');
  const [editedPhone, setEditedPhone] = useState<string | null>(null);
  const [phoneError, setPhoneError] = useState<'required' | 'invalid' | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notes, setNotes] = useState<string[]>([]);
  const request = useRef<{ choice: string; id: string } | null>(null);
  const tenantId = draft.tenant?.id;
  const copy = t.onboarding.start;
  const templates = flow?.catalog.agentTemplates ?? [];
  const selected = templates.some(entry => entry.id === choice) ? choice : '';
  const savedPhone = draft.tenant?.draft_admin_phone ?? draft.tenant?.agent_config?.admin_phone;
  const phone = editedPhone ?? (typeof savedPhone === 'string' ? savedPhone : '');
  const needs = Object.entries(flow?.catalog.needLibrary ?? {});
  const needLabels: Record<string, string> = copy.templateNeedLabels;
  const included = (flow?.template_libs?.[selected] ?? []).map(name => {
    const key = needs.find(([, need]) => need.name === name)?.[0];
    return (key && needLabels[key]) || name;
  });

  useEffect(() => {
    if (!tenantId || prelaunch) return;
    let current = true;
    void fetchFlow().then(payload => {
      if (!current) return;
      if (payload.tenant_id !== tenantId) throw new Error('business-changed');
      const options = payload.catalog.agentTemplates;
      const saved = !payload.draft_migrated ? payload.draft?.template : null;
      const initial = options.find(entry => entry.id === saved)
        ?? options.find(entry => entry.id === 'receptionist') ?? options[0];
      setChoice(initial?.id ?? '');
      setFlow(payload);
      setCatalogStatus('ready');
    }).catch(() => { if (current) setCatalogStatus('failed'); });
    return () => { current = false; };
  }, [attempt, prelaunch, tenantId]);

  function retryCatalog() {
    setCatalogStatus('loading');
    setAttempt(value => value + 1);
  }

  function showPhoneError(reason: 'required' | 'invalid') {
    setPhoneError(reason);
    document.getElementById('start-phone')?.focus();
  }

  async function handleNext() {
    const business = draft.tenant;
    if (saving || !selected || !business || catalogStatus !== 'ready') return;
    setError('');
    if (!phone.trim()) {
      showPhoneError('required');
      return;
    }
    setPhoneError(null);
    setSaving(true);
    try {
      const spec = JSON.stringify([business.id, selected, phone.trim()]);
      if (request.current?.choice !== spec) request.current = { choice: spec, id: crypto.randomUUID() };
      const result = await applyOnboardingTemplate({
        template: selected,
        tenant_id: business.id,
        admin_phone: phone.trim(),
        request_id: request.current.id,
      });
      if (result.notes?.length) {
        setNotes(result.notes);
        request.current = null;
        return;
      }
      router.push('/start/preview');
    } catch (err) {
      if (err instanceof ApiError && err.status === 422 && err.detail.includes('invalid_notification_phone')) {
        showPhoneError('invalid');
      } else {
        setError(copy.error);
      }
    } finally {
      setSaving(false);
    }
  }

  if (prelaunch) return <ComingSoon resume />;
  return (
    <StartShell
      stepLabel={copy.stepTemplate}
      title={copy.templateTitle}
      footer={<>
        <Link href="/start" className="inline-flex min-h-11 items-center rounded-sm text-sm text-muted-foreground hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">{copy.back}</Link>
        <Button size="lg" type="submit" form="start-template-form" loading={saving} disabled={!selected || catalogStatus !== 'ready'}
          className="focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary">
          {saving ? copy.saving : notes.length ? copy.retry : copy.next}
        </Button>
      </>}
    >
      {!draft.tenant ? <StartDraftNotice status={draft.status} retry={draft.retry} /> : catalogStatus === 'loading' ? (
        <p role="status" data-testid="template-skeleton" className="text-sm text-muted-foreground">{copy.loadingTemplates}</p>
      ) : catalogStatus === 'failed' || templates.length === 0 ? (
        <div className="space-y-2 text-sm text-muted-foreground">
          <p role={catalogStatus === 'failed' ? 'alert' : 'status'}>
            {catalogStatus === 'failed' ? copy.templatesUnavailable : copy.templatesEmpty}
          </p>
          <Button onClick={retryCatalog}>{copy.retry}</Button>
        </div>
      ) : (
        <form id="start-template-form" className="space-y-4" noValidate
          onSubmit={event => { event.preventDefault(); void handleNext(); }}>
          <fieldset className="grid gap-2 sm:grid-cols-2" disabled={saving}>
            <legend className="sr-only">{copy.templateTitle}</legend>
            {templates.map(entry => {
              const id = entry.id as keyof typeof icons;
              const Icon = icons[id] ?? Phone;
              const label = copy.templateOptions[id] ?? entry;
              return (
                <label key={entry.id} className={cn(
                  'vn-start-choice flex min-w-0 cursor-pointer items-start gap-2 rounded-[var(--radius-card)] border p-3',
                  selected === entry.id ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
                )}>
                  <input type="radio" name="start-template" className="sr-only" checked={selected === entry.id}
                    onChange={() => { setChoice(entry.id); setNotes([]); setError(''); }} />
                  <Icon size={18} aria-hidden className="mt-0.5 shrink-0 text-primary" />
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">{label.name}</span>
                    <span className="block text-xs text-muted-foreground">{label.desc}</span>
                  </span>
                </label>
              );
            })}
          </fieldset>
          {included.length > 0 && <section aria-labelledby="start-draft-contents" className="space-y-0.5 text-sm">
            <h2 id="start-draft-contents" className="font-medium">{copy.templateIncludes}</h2>
            <p className="leading-relaxed text-muted-foreground">{new Intl.ListFormat(locale).format(included)}</p>
          </section>}
          <div className="space-y-1.5 border-t border-border pt-4">
            <label htmlFor="start-phone" className="block text-sm font-medium">{copy.templatePhone}</label>
            <Input id="start-phone" className="h-11" type="tel" inputMode="tel" autoComplete="tel" required
              maxLength={32} value={phone} readOnly={saving}
              aria-invalid={Boolean(phoneError)} aria-describedby={phoneError ? 'start-phone-error start-phone-help' : 'start-phone-help'}
              onChange={event => { setEditedPhone(event.target.value); setPhoneError(null); setNotes([]); setError(''); }}
            />
            {phoneError && <p id="start-phone-error" role="alert" className="text-sm text-destructive">
              {phoneError === 'required' ? copy.templatePhoneRequired : copy.templatePhoneInvalid}
            </p>}
            <p id="start-phone-help" className="text-xs leading-relaxed text-muted-foreground">{copy.templatePhoneHelp}</p>
          </div>
          {notes.length > 0 && <div role="status" className="space-y-2 rounded-[var(--radius-card)] border border-border p-3 text-sm">
            <p className="font-medium">{copy.templateSavedWithNotes}</p>
            <ul className="list-disc space-y-1 pl-5" lang="id">{notes.map(note => <li key={note}>{note}</li>)}</ul>
            <Button type="button" variant="outline" disabled={saving} onClick={() => router.push('/start/preview')}>{copy.templateContinue}</Button>
          </div>}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        </form>
      )}
    </StartShell>
  );
}
