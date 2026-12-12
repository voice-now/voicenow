'use client';

import { useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { Check, ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { apiFetch } from '@/lib/api';
import { fetchInstallState, type InstallState } from '@/lib/install';

/**
 * D1: first-run install facts on the auth screens.
 *
 * The install is unclaimed only once. When it is, /login shows three honest
 * checks read from this machine: the database and the model endpoint (which
 * may be remote, and is probed server-side) come from `/api/install/state`, the
 * containers from `/healthz`. A failed read falls back to "unreachable"
 * instead of blocking sign-in.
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

type ProviderLabels = { openaiCompat: string };
type CheckDetail = { label: string };
type CheckRow = { key: string; label: string; value: string; ok: boolean; detail: CheckDetail | null };

/** A provider is a machine fact; the strip shows only its human label. */
function providerDetail(provider: string, labels: ProviderLabels): CheckDetail {
  if (provider === 'openai_compat') return { label: labels.openaiCompat };
  const known: Record<string, string> = { ollama: 'Ollama' };
  const label = known[provider] ?? provider.replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
  return { label };
}

function checkRows(state: InstallState, containers: ContainerState, b: {
  checks: { database: string; model: string; containers: string };
  ok: string;
  missing: string;
  unknown: string;
  providerLabels: ProviderLabels;
}): CheckRow[] {
  const database = state.checks?.database ? b.ok : b.missing;
  const model = state.checks?.model?.configured ? b.ok : b.missing;
  const provider = state.checks?.model?.configured ? state.checks.model.provider : null;
  return [
    { key: 'database', label: b.checks.database, value: database, ok: database === b.ok, detail: null },
    {
      key: 'model',
      label: b.checks.model,
      value: model,
      ok: model === b.ok,
      detail: provider ? providerDetail(String(provider), b.providerLabels) : null,
    },
    {
      key: 'containers',
      label: b.checks.containers,
      value: containers === 'ok' ? b.ok : b.unknown,
      ok: containers === 'ok',
      detail: null,
    },
  ];
}

/**
 * The three checks, as one readiness strip: label on the left, a quiet status
 * on the right with a 16 px check when ready, and one human detail line under
 * the label. Machine facts (the provider slug and the endpoints the strip read)
 * sit behind a collapsed "Technical details" disclosure instead of in the
 * first-run copy.
 *
 * From md up a single hairline spine runs beside the rows and shows one node
 * dot per check; below md the strip stacks and the spine is gone.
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
  const provider = state.checks?.model?.configured ? state.checks.model?.provider : null;

  return (
    <div className={className}>
      <div className="relative">
        <span
          aria-hidden
          className="pointer-events-none absolute bottom-0 left-[3px] top-0 hidden w-px bg-border md:block"
        />
        <p className="text-xs leading-relaxed text-muted-foreground md:pl-6">{b.checksLabel}</p>
        <dl className="mt-3 divide-y divide-border">
          {rows.map((row) => (
            <div
              key={row.key}
              className="relative grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 py-3 md:pl-6"
            >
              <span
                aria-hidden
                className="absolute left-0 top-1/2 hidden h-[7px] w-[7px] -translate-y-1/2 rounded-full border border-border bg-background md:block"
              />
              <dt className="min-w-0">
                <span className="block text-sm text-foreground">{row.label}</span>
                {row.detail ? (
                  <span className="mt-0.5 block text-xs leading-snug text-muted-foreground">{row.detail.label}</span>
                ) : null}
              </dt>
              <dd className="justify-self-end text-right">
                <span
                  className={
                    row.ok
                      ? 'inline-flex items-center gap-1.5 text-sm font-medium text-primary'
                      : 'inline-flex items-center gap-1.5 text-sm text-muted-foreground'
                  }
                >
                  {row.ok ? <Check className="h-4 w-4 shrink-0" strokeWidth={1} aria-hidden /> : null}
                  {row.value}
                </span>
              </dd>
            </div>
          ))}
        </dl>
      </div>

      <div className="mt-4 border-t border-border md:pl-6">
        <details className="group" data-testid="technical-details">
          <summary className="flex min-h-[44px] cursor-pointer list-none items-center justify-between gap-3 rounded-md text-sm font-medium text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
            <span>{b.technical.summary}</span>
            <ChevronDown
              className="h-4 w-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180 motion-reduce:transition-none"
              aria-hidden
            />
          </summary>
          <dl className="space-y-1 pb-1 text-xs leading-relaxed text-muted-foreground">
            <div className="flex items-baseline justify-between gap-4">
              <dt>{b.technical.provider}</dt>
              <dd className="text-right font-mono text-[11px] text-foreground/80">
                {provider ? String(provider) : b.missing}
              </dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt>{b.technical.readFrom}</dt>
              <dd className="text-right font-mono text-[11px] text-foreground/80">
                {'/api/install/state'}
                <br />
                {'/healthz'}
              </dd>
            </div>
          </dl>
        </details>
      </div>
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
  children,
}: {
  state: InstallState | null;
  /** Test and preview seam: a known `/healthz` result before the fetch lands. */
  containers?: ContainerState;
  /** False when the screen already renders the strip elsewhere. */
  showChecks?: boolean;
  /** The collapsed secondary route (sign-in disclosure) sits under the claim CTA. */
  children?: ReactNode;
}) {
  const { t } = useT();
  const b = t.onboarding.wizard.banner;
  const containers = useContainers(knownContainers);

  if (!shouldShowFirstRun(state)) return null;

  return (
    <section data-testid="first-run-banner">
      <h2 className="break-words text-pretty text-xl font-medium leading-tight tracking-tight text-foreground">{b.title}</h2>
      <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{b.next}</p>
      <Button asChild className="mt-5 h-11 w-full">
        <Link href="/signup">{b.action}</Link>
      </Button>
      {children}
      {showChecks ? <InstallChecks state={state} containers={containers} className="mt-6" /> : null}
    </section>
  );
}
