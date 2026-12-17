'use client';

import Link from 'next/link';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { ArrowUpRight, ChevronRight } from 'lucide-react';
import { ErrorState } from '@/components/ui/error-state';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { ApiError } from '@/lib/api';
import type { HelpAgentState, HelpFaqId } from '@/lib/i18n/dictionaries/help.id';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { useAgentMe } from '@/lib/queries';
import { useWaStatus } from '@/lib/use-wa-status';
import { projectUrl } from '@/lib/project-site';

const BUILD_SHA = process.env.NEXT_PUBLIC_VERCEL_GIT_COMMIT_SHA?.slice(0, 7) ?? '';

const SUPPORT_DOCS_URL = 'https://github.com/voice-now/voicenow/tree/main/docs';
const DOCS_PRIVACY_URL = 'https://github.com/voice-now/voicenow/blob/main/docs/setup/privacy-and-data.md';
const PRIVACY_POLICY_URL = projectUrl('/privacy');

const FAQ_LINKS: Record<HelpFaqId, string> = {
  requests: '/reservations',
  staff: '/inbox',
  knowledge: '/knowledge',
  test: '/agents/uji',
  disconnect: '/connect',
  whatsappModes: '/setup',
  whatsappHistory: '/setup',
  whatsappCalling: '/setup',
  whatsappSwitch: '/settings#set-channels',
  whatsappLimits: '/setup',
  notifications: '/settings#set-team',
  recording: '/inbox',
  deletion: DOCS_PRIVACY_URL,
};

const AGENT_VARIANT: Record<HelpAgentState, StatusBadgeVariant> = {
  published: 'green',
  draft: 'amber',
  suspended: 'red',
  expired: 'amber',
};

/**
 * Help content: compact service status, FAQ, documentation, and legal links.
 */
export function SettingsHelpSection() {
  const { t } = useT();
  const h = t.help;
  const w = t.common.waStatus;
  const loading = t.common.state.loading;
  const { waStatus } = useWaStatus();
  const agentQ = useAgentMe();
  const agent = agentQ.data;

  const wa: { variant: StatusBadgeVariant; label: string } =
    waStatus === 'logged_in'
      ? { variant: 'green', label: w.connectedShort }
      : waStatus === 'qr_pending'
        ? { variant: 'amber', label: w.waitingScan }
        : waStatus === 'offline'
          ? { variant: 'red', label: w.notConnected }
          : waStatus === 'unknown'
            ? { variant: 'gray', label: w.unknown }
            : { variant: 'gray', label: loading };

  const agentState: HelpAgentState | null = !agent
    ? null
    : agent.status === 'suspended'
      ? 'suspended'
      : agent.status === 'expired'
        ? 'expired'
        : agent.published_at
          ? 'published'
          : 'draft';

  const agentError =
    agentQ.error instanceof ApiError
      ? apiErrorMessage(agentQ.error, t.common.httpError)
      : t.common.httpError.generic;

  const agentStatus = agentState
    ? { variant: AGENT_VARIANT[agentState], label: h.status.agentState[agentState].label }
    : { variant: 'gray' as StatusBadgeVariant, label: loading };

  return (
    <div className="space-y-6">
      <section className="overflow-hidden rounded-[var(--radius-card)] border border-border" data-testid="help-status">
        <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
          <h3 className="text-sm font-semibold">{h.status.title}</h3>
          <Link href="/dashboard" className="rounded-sm text-xs font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
            {h.status.dashboardLink}
          </Link>
        </div>
        <dl className="divide-y divide-border" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
            <dt className="text-sm font-medium">{h.status.wa}</dt>
            <dd className="flex flex-wrap items-center gap-3">
              <StatusBadge variant={wa.variant}>{wa.label}</StatusBadge>
              <Link href="/connect" className="inline-flex items-center gap-1 rounded-sm text-xs font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
                {h.status.waLink} <ArrowUpRight className="size-3.5" aria-hidden />
              </Link>
            </dd>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
            <dt className="text-sm font-medium">{h.status.agent}</dt>
            <dd className="flex flex-wrap items-center gap-3">
              <StatusBadge variant={agentStatus.variant}>{agentStatus.label}</StatusBadge>
              <Link href="/agents/config" className="inline-flex items-center gap-1 rounded-sm text-xs font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
                {h.status.agentLink} <ArrowUpRight className="size-3.5" aria-hidden />
              </Link>
            </dd>
          </div>
        </dl>
        {agentQ.isError && !agent ? (
          <div className="border-t border-border px-4 py-3">
            <ErrorState message={agentError} onRetry={() => void agentQ.refetch()} />
          </div>
        ) : null}
      </section>

      <div className="space-y-2" data-testid="help-faq">
        <h3 className="text-sm font-semibold">{h.faq.title}</h3>
        <Accordion type="single" collapsible className="w-full">
          {(Object.keys(FAQ_LINKS) as HelpFaqId[]).map((id) => {
            const item = h.faq.items[id];
            return (
              <AccordionItem key={id} value={id} className="border-b-0">
                <AccordionTrigger className="py-3 text-sm font-medium hover:no-underline">{item.q}</AccordionTrigger>
                <AccordionContent className="pb-3 text-[13px] leading-relaxed text-[hsl(var(--muted-foreground))]">
                  <p>{item.a}</p>
                  <Link
                    href={FAQ_LINKS[id]}
                    className="mt-1 inline-flex min-h-9 items-center gap-1 rounded-sm text-[13px] font-semibold text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                  >
                    {item.link} <ArrowUpRight className="size-3.5" aria-hidden />
                  </Link>
                </AccordionContent>
              </AccordionItem>
            );
          })}
        </Accordion>
      </div>

      <div className="set-grid">
        <div className="well space-y-2" data-testid="help-contact">
          <h3 className="text-sm font-semibold">{h.contact.title}</h3>
          <a
            href={SUPPORT_DOCS_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-9 items-center gap-1.5 rounded-sm text-sm font-medium text-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            {h.contact.support} <ArrowUpRight className="size-3.5" aria-hidden />
          </a>
          <a
            href={PRIVACY_POLICY_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="flex min-h-9 items-center gap-1.5 rounded-sm text-sm text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            {h.contact.privacy} <ArrowUpRight className="size-3.5" aria-hidden />
          </a>
        </div>

        <div className="well space-y-2" data-testid="help-docs">
          <h3 className="text-sm font-semibold">{h.docs.title}</h3>
          <ul className="divide-y divide-[hsl(var(--hairline))]">
            {([
              [projectUrl('/terms'), h.docs.terms],
              [projectUrl('/privacy'), h.docs.privacy],
            ] as const).map(([href, label]) => (
              <li key={href}>
                <Link
                  href={href}
                  className="flex min-h-9 items-center justify-between gap-2 rounded-sm text-sm font-medium hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
                >
                  {label}
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
          {BUILD_SHA ? (
            <p className="pt-1 text-xs text-muted-foreground" data-testid="help-version">
              {h.version} <span className="font-mono">{BUILD_SHA}</span>
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
