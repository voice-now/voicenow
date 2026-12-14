'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Building2, Briefcase, Stethoscope, Store, Truck, UtensilsCrossed } from 'lucide-react';
import { usePrelaunch } from '@/components/prelaunch-state';
import { ComingSoon } from '@/components/marketing/prelaunch';
import { StartDraftNotice, useStartDraft } from '@/components/start/start-draft';
import { StartShell } from '@/components/start/start-shell';
import { ConsoleIllustration } from '@/components/vn/console-state';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';
import { VERTICALS, saveBusinessBasics, type Vertical } from '@/lib/start/tenant';
import { InstallBlockedError } from '@/lib/install';

const icons = {
  villa: Building2, restaurant: UtensilsCrossed, clinic: Stethoscope,
  retail: Store, properti: Briefcase, logistik: Truck,
};

export default function StartPage() {
  const { t } = useT();
  const router = useRouter();
  const prelaunch = usePrelaunch();
  const draft = useStartDraft(!prelaunch, { redirectCompleted: true });
  const [name, setName] = useState<string | null>(null);
  const [vertical, setVertical] = useState<Vertical | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [invalid, setInvalid] = useState<'name' | 'vertical' | null>(null);
  const businessName = name ?? draft.tenant?.name ?? '';
  const storedVertical = draft.tenant?.vertical as Vertical | null;
  const picked = vertical ?? (storedVertical && VERTICALS.includes(storedVertical) ? storedVertical : null);
  const copy = t.onboarding.start;
  const fields = t.onboarding.business;

  function clearError() {
    setError('');
    setInvalid(null);
  }

  async function handleNext() {
    if (saving || draft.status !== 'ready') return;
    if (!businessName.trim() || !picked) {
      const missingName = !businessName.trim();
      setInvalid(missingName ? 'name' : 'vertical');
      setError(missingName ? fields.nameRequired : fields.verticalRequired);
      document.getElementById(missingName ? 'start-name' : 'start-vertical-villa')?.focus();
      return;
    }
    clearError();
    setSaving(true);
    try {
      await saveBusinessBasics({ name: businessName, vertical: picked, existing: draft.tenant });
      router.push('/start/template');
    } catch (e) {
      if (e instanceof InstallBlockedError) {
        router.replace(`/signup?error=${e.code}`);
        return;
      }
      setError(copy.error);
    } finally {
      setSaving(false);
    }
  }

  if (prelaunch) return <ComingSoon resume />;
  return (
    <StartShell
      stepLabel={copy.step1}
      title={copy.businessTitle}
      footer={
        <Button size="lg" loading={saving} disabled={draft.status !== 'ready'} onClick={handleNext}
          className="w-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:scale-[0.99] disabled:pointer-events-none disabled:opacity-50 sm:ml-auto sm:w-auto">
          {saving ? copy.saving : copy.next}
        </Button>
      }
    >
      {draft.status !== 'ready' ? <StartDraftNotice status={draft.status} retry={draft.retry} /> : (
        <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_11rem] md:items-start">
          <div className="min-w-0 space-y-5">
            <div className="space-y-1.5">
              <label htmlFor="start-name" className="block text-sm font-medium">{fields.nameLabel}</label>
              <Input id="start-name" data-testid="start-name" className="h-11 max-w-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50" value={businessName}
                aria-invalid={invalid === 'name'}
                aria-describedby={invalid === 'name' ? 'start-business-error' : undefined}
                placeholder={fields.namePlaceholder} autoComplete="organization"
                onChange={event => { setName(event.target.value); clearError(); }} onKeyDown={event => { if (event.key === 'Enter') handleNext(); }}
              />
            </div>
            <fieldset className="space-y-2" aria-describedby={invalid === 'vertical' ? 'start-business-error' : undefined}>
              <legend className="text-sm font-medium">{fields.verticalLabel}</legend>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {VERTICALS.map(id => {
                  const Icon = icons[id];
                  return (
                    <label key={id} className={cn(
                      'vn-start-choice flex min-w-0 cursor-pointer items-start gap-2.5 rounded-[var(--radius-card)] border p-3 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 has-[:focus-visible]:outline-none has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2 active:scale-[0.99] disabled:pointer-events-none disabled:opacity-50',
                      picked === id ? 'border-primary bg-accent' : 'border-border bg-card hover:bg-secondary',
                    )}>
                      <input id={'start-vertical-' + id} type="radio" name="start-vertical" checked={picked === id}
                        required data-testid={'start-vertical-' + id} className="sr-only"
                        onChange={() => { setVertical(id); clearError(); }}
                      />
                      <Icon size={18} aria-hidden className="mt-0.5 shrink-0 text-primary" />
                      <span className="min-w-0 text-sm font-medium">{fields.verticals[id].label}</span>
                    </label>
                  );
                })}
              </div>
            </fieldset>
            {error && <p id="start-business-error" role="alert" className="text-sm text-destructive">{error}</p>}
          </div>
          <div className="hidden md:flex md:items-center md:justify-center md:pt-4" aria-hidden>
            <ConsoleIllustration kind="start" className="h-auto w-44 sm:w-44" />
          </div>
        </div>
      )}
    </StartShell>
  );
}
