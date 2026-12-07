'use client';

import type { ReactNode } from 'react';
import Link from 'next/link';
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from '@/components/ui/accordion';
import { ArrowRight, ChevronRight } from 'lucide-react';
import { ErrorState } from '@/components/ui/error-state';
import { StatusBadge, type StatusBadgeVariant } from '@/components/vn/status-badge';
import { ApiError } from '@/lib/api';
import type { HelpAgentState, HelpFaqId } from '@/lib/i18n/dictionaries/help.id';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { useAgentMe } from '@/lib/queries';
import { useWaStatus } from '@/lib/use-wa-status';

const BUILD_SHA = process.env.NEXT_PUBLIC_VERCEL_GIT_COMMIT_SHA?.slice(0, 7) ?? '';

const FAQ_LINKS: Record<HelpFaqId, string> = {
  requests: '/reservations',
  staff: '/reservations',
  knowledge: '/knowledge',
  test: '/realtime',
  disconnect: '/connect',
  whatsappModes: '/guide/menghubungkan-whatsapp',
  whatsappHistory: '/guide/menghubungkan-whatsapp',
  whatsappCalling: '/guide/menghubungkan-whatsapp',
  whatsappSwitch: '/settings#set-channels',
  whatsappLimits: '/guide/menghubungkan-whatsapp',
  notifications: '/settings#set-team',
  trial: '/billing',
  plans: '/billing',
  quota: '/billing',
  cancel: '/refund',
  recording: '/calls',
  deletion: '/privacy',
};

const AGENT_VARIANT: Record<HelpAgentState, StatusBadgeVariant> = {
  published: 'green',
  draft: 'amber',
  suspended: 'red',
  expired: 'amber',
};

const SUPPORT_EMAIL = 'support@voicenow.id';
const PRIVACY_EMAIL = 'privacy@voicenow.id';

function ArrowLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link
      href={href}
      className="inline-flex min-h-11 items-center gap-1 text-[13px] font-semibold text-primary hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
    >
      {children} <ArrowRight className="size-3.5" aria-hidden />
    </Link>
  );
}

function StatusRow({
  label,
  variant,
  value,
  help,
  href,
  link,
}: {
  label: string;
  variant: StatusBadgeVariant;
  value: string;
  help: string;
  href: string;
  link: string;
}) {
  return (
    <div className="grid gap-x-3 gap-y-1 py-3 sm:grid-cols-[112px_minmax(0,1fr)_auto] sm:items-center">
      <dt className="text-sm font-medium">{label}</dt>
      <dd className="min-w-0 space-y-1">
        <StatusBadge variant={variant} className="max-w-full whitespace-normal">
          {value}
        </StatusBadge>
        {help ? <p className="text-xs text-muted-foreground">{help}</p> : null}
      </dd>
      <dd>
        <ArrowLink href={href}>{link}</ArrowLink>
      </dd>
    </div>
  );
}

/**
 * Konten Bantuan, status layanan, FAQ, dan kontak yang terintegrasi ke `Pengaturan -> Bantuan & FAQ`.
 */
export function SettingsHelpSection() {
  const { t } = useT();
  const h = t.help;
  const w = t.common.waStatus;
  const loading = t.common.state.loading;
  const { waStatus } = useWaStatus();
  const agentQ = useAgentMe();
  const agent = agentQ.data;

  const wa: { variant: StatusBadgeVariant; label: string; help: string } =
    waStatus === 'logged_in'
      ? { variant: 'green', label: w.connectedShort, help: h.status.waHelp.logged_in }
      : waStatus === 'qr_pending'
        ? { variant: 'amber', label: w.waitingScan, help: h.status.waHelp.qr_pending }
        : waStatus === 'offline'
          ? { variant: 'red', label: w.notConnected, help: h.status.waHelp.offline }
          : waStatus === 'unknown'
            ? { variant: 'gray', label: w.unknown, help: h.status.waHelp.unknown }
            : { variant: 'gray', label: loading, help: '' };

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

  return (
    <div className="space-y-6">
      <div className="space-y-2" data-testid="help-status">
        <h3 className="text-sm font-semibold">{h.status.title}</h3>
        <p className="text-xs text-muted-foreground">{h.status.sub}</p>
        <dl className="divide-y divide-[hsl(var(--hairline))]" aria-live="polite">
          <StatusRow
            label={h.status.wa}
            variant={wa.variant}
            value={wa.label}
            help={wa.help}
            href="/connect"
            link={h.status.waLink}
          />
          {agentState ? (
            <StatusRow
              label={h.status.agent}
              variant={AGENT_VARIANT[agentState]}
              value={h.status.agentState[agentState].label}
              help={h.status.agentState[agentState].help}
              href={agentState === 'expired' ? '/billing' : '/agents/config'}
              link={agentState === 'expired' ? h.status.billingLink : h.status.agentLink}
            />
          ) : agentQ.isError ? null : (
            <StatusRow
              label={h.status.agent}
              variant="gray"
              value={loading}
              help=""
              href="/agents/config"
              link={h.status.agentLink}
            />
          )}
        </dl>
        {agentQ.isError && !agent ? (
          <ErrorState message={agentError} onRetry={() => void agentQ.refetch()} />
        ) : null}
        <div className="border-t border-[hsl(var(--hairline))] pt-2">
          <p className="text-xs text-muted-foreground">{h.status.readiness}</p>
          <ArrowLink href="/dashboard">{h.status.dashboardLink}</ArrowLink>
        </div>
      </div>

      <div className="border-t border-[hsl(var(--hairline))] pt-4 space-y-2" data-testid="help-faq">
        <h3 className="text-sm font-semibold">{h.faq.title}</h3>
        <p className="text-xs text-muted-foreground">{h.faq.sub}</p>
        <Accordion type="single" collapsible className="w-full">
          {(Object.keys(FAQ_LINKS) as HelpFaqId[]).map((id) => {
            const item = h.faq.items[id];
            return (
              <AccordionItem key={id} value={id} className="border-b-0">
                <AccordionTrigger className="py-3 text-sm font-medium hover:no-underline">{item.q}</AccordionTrigger>
                <AccordionContent className="pb-3 text-[13px] leading-relaxed text-[hsl(var(--muted-foreground))]">
                  <p>{item.a}</p>
                  <ArrowLink href={FAQ_LINKS[id]}>{item.link}</ArrowLink>
                </AccordionContent>
              </AccordionItem>
            );
          })}
        </Accordion>
      </div>

      <div className="set-grid">
        <div className="well space-y-2" data-testid="help-contact">
          <h3 className="text-sm font-semibold">{h.contact.title}</h3>
          <p className="text-xs text-muted-foreground">{h.contact.sub}</p>
          <dl className="space-y-1.5 pt-1">
            {([
              [h.contact.support, SUPPORT_EMAIL],
              [h.contact.privacy, PRIVACY_EMAIL],
            ] as const).map(([label, email]) => (
              <div key={email}>
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd>
                  <a href={`mailto:${email}`} className="break-all text-sm font-semibold text-primary hover:underline">
                    {email}
                  </a>
                </dd>
              </div>
            ))}
          </dl>
          <p className="text-xs text-muted-foreground">{h.contact.tip}</p>
        </div>

        <div className="well space-y-2" data-testid="help-docs">
          <h3 className="text-sm font-semibold">{h.docs.title}</h3>
          <ul className="divide-y divide-[hsl(var(--hairline))]">
            {([
              ['/terms', h.docs.terms],
              ['/privacy', h.docs.privacy],
              ['/refund', h.docs.refund],
            ] as const).map(([href, label]) => (
              <li key={href}>
                <Link
                  href={href}
                  className="flex min-h-10 items-center justify-between gap-2 text-sm font-medium hover:text-primary"
                >
                  {label}
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
          {BUILD_SHA ? (
            <p className="pt-2 text-xs text-muted-foreground" data-testid="help-version">
              {h.version} <span className="font-mono">{BUILD_SHA}</span>
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
