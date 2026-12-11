'use client';

import { useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useT } from '@/lib/i18n/use-t';
import { apiFetch } from '@/lib/api';
import { fetchInstallState, type InstallState } from '@/lib/install';

/**
 * D1: first-run install facts on the auth screens.
 *
 * The install is unclaimed only once. When it is, /login shows three honest
 * checks read from this machine: the database and the local model come from
 * `/api/install/state`, the containers from `/healthz`. A failed read falls
 * back to "unreachable" instead of blocking sign-in.
 *
 * `FirstRunBannerSlot` owns that read for the whole auth screen (left column
 * and action card need the same facts), and `FirstRunBanner` renders the claim
 * block. The claim copy lives in `onboarding.wizard.banner`; the surrounding
 * first-run composition copy lives in `auth.login.firstRun`.
 */

export function shouldShowFirstRun(state: InstallState | null): boolean {
  return Boolean(state && state.claimed === false);
}

export type ContainerState = 'ok' | 'unknown';

export type InstallFacts = {
  state: InstallState | null;
  /** False until the install read has settled, so the layout never guesses. */
  checked: boolean;
  containers: ContainerState;
};

/** One read of the install facts, shared by every first-run block on the screen. */
export function useInstallFacts(): InstallFacts {
  const [state, setState] = useState<InstallState | null>(null);
  const [checked, setChecked] = useState(false);
  const [containers, setContainers] = useState<ContainerState>('unknown');

  useEffect(() => {
    let cancelled = false;
    // The auth form must never wait on this read forever: a proxy that hangs
    // still lets people sign in, falling back to the normal claimed layout.
    const guard = setTimeout(() => {
      if (!cancelled) setChecked(true);
    }, 2000);
    fetchInstallState()
      .then((next) => {
        if (!cancelled) setState(next);
      })
      .finally(() => {
        clearTimeout(guard);
        if (!cancelled) setChecked(true);
      });
    apiFetch<{ status?: string }>('/healthz')
      .then((body) => {
        if (!cancelled) setContainers(body?.status === 'ok' ? 'ok' : 'unknown');
      })
      .catch(() => {
        if (!cancelled) setContainers('unknown');
      });
    return () => {
      cancelled = true;
      clearTimeout(guard);
    };
  }, []);

  return { state, checked, containers };
}

/** The facts slot the auth screens compose around; renders no markup of its own. */
export function FirstRunBannerSlot({ children }: { children: (facts: InstallFacts) => ReactNode }) {
  const facts = useInstallFacts();
  return <>{children(facts)}</>;
}

function useContainers(known?: ContainerState): ContainerState {
  const [containers, setContainers] = useState<ContainerState>(known ?? 'unknown');
  useEffect(() => {
    if (known !== undefined) return;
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
  }, [known]);
  return known ?? containers;
}

type CheckRow = { key: string; label: string; value: string; ok: boolean; detail: string };

function checkRows(state: InstallState, containers: ContainerState, b: {
  checks: { database: string; model: string; containers: string };
  ok: string;
  missing: string;
  unknown: string;
  modelProvider: string;
}): CheckRow[] {
  const database = state.checks?.database ? b.ok : b.missing;
  const model = state.checks?.model?.configured ? b.ok : b.missing;
  const provider = state.checks?.model?.configured ? state.checks.model.provider : null;
  return [
    { key: 'database', label: b.checks.database, value: database, ok: database === b.ok, detail: '' },
    {
      key: 'model',
      label: b.checks.model,
      value: model,
      ok: model === b.ok,
      detail: provider ? b.modelProvider.replace('{provider}', String(provider)) : '',
    },
    {
      key: 'containers',
      label: b.checks.containers,
      value: containers === 'ok' ? b.ok : b.unknown,
      ok: containers === 'ok',
      detail: '',
    },
  ];
}

/**
 * The three checks, as one dense row list at every width: label on the left,
 * a quiet badge on the right, and a mono detail line under the label only when
 * the install actually reports one. Mono is reserved for that machine fact.
 */
export function InstallChecks({
  state,
  containers = 'unknown',
  className = '',
}: {
  state: InstallState | null;
  containers?: ContainerState;
  className?: string;
}) {
  const { t } = useT();
  const b = t.onboarding.wizard.banner;
  if (!shouldShowFirstRun(state) || !state) return null;
  const rows = checkRows(state, containers, b);

  return (
    <div className={className}>
      <p className="text-xs font-medium text-muted-foreground">{b.checksLabel}</p>
      <dl className="mt-2 divide-y divide-border border-y border-border">
        {rows.map((row) => (
          <div key={row.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 py-2.5">
            <dt className="min-w-0">
              <span className="block text-sm text-foreground">{row.label}</span>
              {row.detail ? (
                <span className="mt-0.5 block truncate font-mono text-xs text-muted-foreground">{row.detail}</span>
              ) : null}
            </dt>
            <dd className="justify-self-end">
              <Badge
                variant="outline"
                className={
                  row.ok
                    ? 'border-transparent bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary'
                    : 'border-border bg-transparent px-2 py-0.5 text-xs font-normal text-muted-foreground'
                }
              >
                {row.value}
              </Badge>
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/**
 * The claim block: what this install is, and the one action that finishes it.
 * Rendered inside the auth action card (never as a card of its own). Tests and
 * previews render it standalone; `showChecks` lets the page place the status
 * strip in its left column instead.
 */
export function FirstRunBanner({
  state,
  containers: knownContainers,
  showChecks = true,
}: {
  state: InstallState | null;
  /** Test and preview seam: a known `/healthz` result before the fetch lands. */
  containers?: ContainerState;
  /** False when the screen already renders the strip elsewhere. */
  showChecks?: boolean;
}) {
  const { t } = useT();
  const b = t.onboarding.wizard.banner;
  const containers = useContainers(knownContainers);

  if (!shouldShowFirstRun(state)) return null;

  return (
    <section data-testid="first-run-banner">
      <h1 className="break-words text-pretty text-2xl font-medium leading-tight tracking-tight">{b.title}</h1>
      <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{b.body}</p>
      <Button asChild className="mt-5 h-11 w-full">
        <Link href="/signup">{b.action}</Link>
      </Button>
      <p className="mt-3 text-sm leading-relaxed text-muted-foreground">{b.next}</p>
      {showChecks ? <InstallChecks state={state} containers={containers} className="mt-6" /> : null}
    </section>
  );
}
