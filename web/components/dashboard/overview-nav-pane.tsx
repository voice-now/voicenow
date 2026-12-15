'use client';

import Link from 'next/link';
import {
  Activity,
  BarChart3,
  Bot,
  Check,
  Circle,
  LayoutDashboard,
  MessageSquareText,
  Plug,
  Settings2,
  type LucideIcon,
} from 'lucide-react';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { useAgentMe, useBusinessSettings } from '@/lib/queries';
import { useWaStatus } from '@/lib/use-wa-status';
import { useModelStatus } from '@/lib/model/use-model-status';
import { useActivation } from '@/lib/dashboard/use-activation';
import { useT } from '@/lib/i18n/use-t';
import { cn } from '@/lib/utils';

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2';

/**
 * Panel 2 for /dashboard, /setup, and /connect.
 *
 * - `dashboard`: live Agent, WhatsApp, and AI Model status plus anchor jumps
 *   to the full-width Panel 3 sections.
 * - `setup`: live four-step setup checklist with quick jumps into the model
 *   step, Meta wizard, MCP panel, and Agent Studio.
 */
export function OverviewNavPane({ mode }: { mode: 'dashboard' | 'setup' }) {
  const { locale } = useT();
  const en = locale === 'en';
  const agentQ = useAgentMe();
  const settingsQ = useBusinessSettings();
  const { waStatus } = useWaStatus();
  const modelQ = useModelStatus();
  const activation = useActivation();

  const agent = agentQ.data;
  const paused = settingsQ.data?.agent_paused === true;
  const published = Boolean(agent?.published_at) || agent?.status === 'active';
  const agentLabel = agentQ.isPending
    ? (en ? 'Checking' : 'Memeriksa')
    : agentQ.isError
      ? (en ? 'Unavailable' : 'Tidak tersedia')
      : paused
        ? (en ? 'Paused' : 'Dijeda')
        : published
          ? (en ? 'Active' : 'Aktif')
          : (en ? 'Draft' : 'Draf');
  const agentTone: StatusBadgeVariant = agentQ.isError
    ? 'gray'
    : paused
      ? 'amber'
      : published
        ? 'green'
        : 'gray';

  const waLabel = waStatus === 'logged_in'
    ? (en ? 'Connected' : 'Terhubung')
    : waStatus === 'qr_pending'
      ? (en ? 'Pending' : 'Menunggu')
      : waStatus === 'offline'
        ? (en ? 'Not connected' : 'Belum terhubung')
        : (en ? 'Checking' : 'Memeriksa');
  const waTone: StatusBadgeVariant = waStatus === 'logged_in'
    ? 'green'
    : waStatus === 'qr_pending' || waStatus === 'offline'
      ? 'amber'
      : 'gray';

  const modelReady = modelQ.data?.state === 'verified';
  const modelLabel = modelQ.isPending
    ? (en ? 'Checking' : 'Memeriksa')
    : modelReady
      ? (en ? 'Configured' : 'Terpasang')
      : (en ? 'Not configured' : 'Belum diatur');
  const modelTone: StatusBadgeVariant = modelReady ? 'green' : !modelQ.isPending && modelQ.data ? 'amber' : 'gray';

  const dashLinks: { href: string; label: string; icon: LucideIcon }[] = [
    { href: '#dash-overview', label: en ? 'Summary & KPIs' : 'Ringkasan & KPI', icon: LayoutDashboard },
    { href: '#dash-channels', label: en ? 'Channels & AI Model' : 'Kanal & Model AI', icon: Plug },
    { href: '#dash-activity', label: en ? 'Requests & Activity' : 'Permintaan & Aktivitas', icon: Activity },
    { href: '#dash-usage', label: en ? 'Usage & Knowledge' : 'Penggunaan & Pengetahuan', icon: BarChart3 },
  ];

  const testDone = activation.steps.find((step) => step.key === 'test')?.done === true;
  const setupSteps: {
    n: number;
    label: string;
    done: boolean;
    href: string;
    secondary?: { href: string; label: string };
  }[] = [
    {
      n: 1,
      label: en ? 'Workspace & Agent' : 'Workspace & Agen',
      done: Boolean(agent?.name),
      href: '/agents/config',
    },
    {
      n: 2,
      label: en ? 'AI Model & MCP' : 'Model AI & MCP',
      done: modelReady,
      href: '/start/model',
      secondary: { href: '/setup#mcp-setup', label: 'MCP' },
    },
    {
      n: 3,
      label: 'Meta & WhatsApp',
      done: activation.status === 'active',
      href: '/setup#meta-wizard',
    },
    {
      n: 4,
      label: en ? 'Publish & Test' : 'Terbitkan & Uji',
      done: Boolean(agent?.published_at) && testDone,
      href: '/agents/config',
    },
  ];
  const setupDone = setupSteps.filter((step) => step.done).length;

  const title = mode === 'dashboard'
    ? (en ? 'Overview' : 'Ringkasan')
    : (en ? 'Setup' : 'Penyiapan');

  return (
    <div
      className="flex h-full min-h-0 w-full flex-col bg-card"
      data-testid="overview-nav-pane"
      data-mode={mode}
    >
      <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border px-3">
        <div className="flex min-w-0 items-center gap-2">
          {mode === 'dashboard' ? (
            <LayoutDashboard size={15} aria-hidden className="text-muted-foreground" />
          ) : (
            <Settings2 size={15} aria-hidden className="text-muted-foreground" />
          )}
          <span className="truncate text-[13px] font-semibold tracking-[-0.01em]">{title}</span>
        </div>
        {mode === 'setup' && (
          <span
            className="shrink-0 text-xs font-medium text-muted-foreground tabular-nums"
            aria-label={en ? `${setupDone} of 4 setup steps done` : `${setupDone} dari 4 langkah selesai`}
            data-testid="setup-progress-count"
          >
            {setupDone}/4
          </span>
        )}
      </div>

      <div className="flex-1 space-y-5 overflow-y-auto p-3">
        {mode === 'dashboard' ? (
          <>
            <section aria-labelledby="overview-status-heading">
              <h3
                id="overview-status-heading"
                className="mb-2 px-1 text-xs font-medium text-muted-foreground"
              >
                {en ? 'Live status' : 'Status langsung'}
              </h3>
              <ul className="space-y-1" data-testid="overview-status-list">
                <li className="flex items-center justify-between gap-2 rounded-[8px] px-2 py-1.5">
                  <span className="flex min-w-0 items-center gap-2 text-[13px] text-foreground">
                    <Bot size={14} aria-hidden className="shrink-0 text-muted-foreground" />
                    <span className="truncate">{en ? 'Agent' : 'Agen'}</span>
                  </span>
                  <StatusBadge
                    variant={agentTone}
                    className="shrink-0 text-xs"
                    data-testid="overview-agent-status"
                  >
                    {agentLabel}
                  </StatusBadge>
                </li>
                <li className="flex items-center justify-between gap-2 rounded-[8px] px-2 py-1.5">
                  <span className="flex min-w-0 items-center gap-2 text-[13px] text-foreground">
                    <MessageSquareText size={14} aria-hidden className="shrink-0 text-muted-foreground" />
                    <span className="truncate">WhatsApp</span>
                  </span>
                  <StatusBadge
                    variant={waTone}
                    className="shrink-0 text-xs"
                    data-testid="overview-wa-status"
                  >
                    {waLabel}
                  </StatusBadge>
                </li>
                <li className="flex items-center justify-between gap-2 rounded-[8px] px-2 py-1.5">
                  <span className="flex min-w-0 items-center gap-2 text-[13px] text-foreground">
                    <Plug size={14} aria-hidden className="shrink-0 text-muted-foreground" />
                    <span className="truncate">{en ? 'AI Model' : 'Model AI'}</span>
                  </span>
                  <StatusBadge
                    variant={modelTone}
                    className="shrink-0 text-xs"
                    data-testid="overview-model-status"
                  >
                    {modelLabel}
                  </StatusBadge>
                </li>
              </ul>
            </section>

            <nav aria-label={en ? 'Dashboard sections' : 'Bagian dashboard'}>
              <h3 className="mb-2 px-1 text-xs font-medium text-muted-foreground">
                {en ? 'Jump to' : 'Lompat ke'}
              </h3>
              <ul className="flex flex-col gap-0.5">
                {dashLinks.map((link) => {
                  const Icon = link.icon;
                  return (
                    <li key={link.href}>
                      <a
                        href={link.href}
                        data-testid={`overview-jump-${link.href.slice(1)}`}
                        className="flex min-h-10 items-center gap-2.5 rounded-[8px] border border-transparent px-2.5 py-2 text-[13px] font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground active:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                      >
                        <Icon size={14} aria-hidden className="shrink-0" />
                        <span className="truncate">{link.label}</span>
                      </a>
                    </li>
                  );
                })}
              </ul>
            </nav>
          </>
        ) : (
          <section aria-labelledby="setup-checklist-heading">
            <h3
              id="setup-checklist-heading"
              className="mb-2 px-1 text-xs font-medium text-muted-foreground"
            >
              {en ? 'Setup progress' : 'Progres penyiapan'}
            </h3>
            <ol className="flex flex-col gap-1" data-testid="setup-progress">
              {setupSteps.map((step) => (
                <li
                  key={step.n}
                  className="rounded-[8px] border border-border/70 p-2.5"
                  data-done={step.done ? 'true' : 'false'}
                  data-testid={`setup-step-${step.n}`}
                >
                  <div className="flex items-start gap-2">
                    <span
                      aria-hidden
                      className={cn(
                        'mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border text-xs font-semibold tabular-nums',
                        step.done
                          ? 'border-primary bg-accent text-primary'
                          : 'border-border text-muted-foreground',
                      )}
                    >
                      {step.done ? <Check size={12} /> : <Circle size={8} />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px] font-medium leading-snug">
                        {step.n}. {step.label}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                        <Link
                          href={step.href}
                          className={cn(
                            'inline-flex min-h-7 items-center text-xs font-medium text-primary hover:underline',
                            FOCUS_RING,
                          )}
                          data-testid={`setup-step-link-${step.n}`}
                        >
                          {step.done ? (en ? 'Review' : 'Tinjau') : (en ? 'Continue' : 'Lanjutkan')}
                        </Link>
                        {step.secondary && (
                          <Link
                            href={step.secondary.href}
                            className={cn(
                              'inline-flex min-h-7 items-center text-xs font-medium text-muted-foreground hover:text-foreground hover:underline',
                              FOCUS_RING,
                            )}
                            data-testid={`setup-step-secondary-${step.n}`}
                          >
                            {step.secondary.label}
                          </Link>
                        )}
                        <span className="ml-auto text-xs text-muted-foreground">
                          {step.done ? (en ? 'Done' : 'Selesai') : (en ? 'To do' : 'Belum')}
                        </span>
                      </div>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
            <p className="mt-3 px-1 text-xs leading-relaxed text-muted-foreground">
              {en
                ? 'Model, Meta, and MCP setup each have a direct entry beside their step.'
                : 'Model, Meta, dan MCP punya tautan langsung di samping langkahnya.'}
            </p>
          </section>
        )}
      </div>
    </div>
  );
}
