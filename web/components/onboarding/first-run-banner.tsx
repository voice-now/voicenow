'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { apiFetch } from '@/lib/api';
import { fetchInstallState, type InstallState } from '@/lib/install';

/**
 * D1: the first-run banner on /login.
 *
 * It appears only when the install is unclaimed, keeps the existing form
 * untouched below it, and shows three status rows from this install: the
 * database and the local model come from `/api/install/state`, the containers
 * from `/healthz`. A failed read hides the banner rather than blocking sign-in.
 */

export function shouldShowFirstRun(state: InstallState | null): boolean {
  return Boolean(state && state.claimed === false);
}

type ContainerState = 'ok' | 'unknown';

export function FirstRunBanner({
  state,
  containers: knownContainers,
}: {
  state: InstallState | null;
  /** Test and preview seam: a known `/healthz` result before the fetch lands. */
  containers?: ContainerState;
}) {
  const { t } = useT();
  const b = t.onboarding.wizard.banner;
  const [containers, setContainers] = useState<ContainerState>(knownContainers ?? 'unknown');

  useEffect(() => {
    if (knownContainers) return;
    let cancelled = false;
    apiFetch<{ status?: string }>('/healthz')
      .then((body) => {
        if (!cancelled) setContainers(body?.status === 'ok' ? 'ok' : 'unknown');
      })
      .catch(() => {
        if (!cancelled) setContainers('unknown');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (!shouldShowFirstRun(state)) return null;
  const checks = state?.checks;
  const database = checks?.database ? b.ok : b.missing;
  const model = checks?.model?.configured ? b.ok : b.missing;
  const modelDetail = checks?.model?.configured
    ? checks.model.provider
      ? b.modelProvider.replace('{provider}', String(checks.model.provider))
      : ''
    : b.missing;
  const rows = [
    { key: 'database', label: b.checks.database, value: database, detail: '' },
    { key: 'model', label: b.checks.model, value: model, detail: modelDetail },
    { key: 'containers', label: b.checks.containers, value: containers === 'ok' ? b.ok : b.unknown, detail: '' },
  ];

  return (
    <section className="mb-6 rounded-xl border bg-card p-4 shadow-sm sm:p-5" data-testid="first-run-banner">
      <h2 className="text-base font-semibold">{b.title}</h2>
      <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{b.body}</p>
      <dl className="mt-4 space-y-2">
        {rows.map((row) => (
          <div key={row.key} className="flex min-h-6 items-baseline justify-between gap-3 text-sm">
            <dt className="text-muted-foreground">{row.label}</dt>
            <dd className="text-right">
              <span className={row.value === b.ok ? 'font-medium text-[hsl(var(--primary))]' : 'text-muted-foreground'}>
                {row.value}
              </span>
              {row.detail ? <span className="ml-1 text-xs text-muted-foreground">{row.detail}</span> : null}
            </dd>
          </div>
        ))}
      </dl>
      <Button asChild className="mt-4 min-h-11">
        <Link href="/signup">{b.action}</Link>
      </Button>
    </section>
  );
}

/** Fetch the install facts and render the banner only when they say unclaimed. */
export function FirstRunBannerSlot() {
  const [state, setState] = useState<InstallState | null>(null);
  useEffect(() => {
    let cancelled = false;
    fetchInstallState().then((next) => {
      if (!cancelled) setState(next);
    });
    return () => {
      cancelled = true;
    };
  }, []);
  return <FirstRunBanner state={state} />;
}
