'use client';

import { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Inbox as InboxIcon, PhoneCall } from 'lucide-react';
import { EmptyState } from '@/components/ui/empty-state';
import {
  useAgentMe,
  useAnalyticsSummary,
  useBusinessSettings,
  useCallsList,
  useIntegrations,
  useInboxQueue,
  useOpsState,
  usePatchBusinessSettings,
  useTickets,
  type Ticket,
} from '@/lib/queries';
import { ConsoleSkeleton, ConsoleState } from '@/components/vn/console-state';
import { useWaStatus } from '@/lib/use-wa-status';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { PromiseMetrics } from '@/components/operations/promise-metrics';
import { PromiseQueue } from '@/components/operations/ticket-promise';
import { TicketDrawer } from '@/components/board/ticket-drawer';
import { SetupGuide } from '@/components/dashboard/setup-guide';
import { FinishSetupReminder } from '@/components/dashboard/finish-setup-reminder';
import { InstallBusinessCard } from '@/components/dashboard/install-business-card';
import { WhatsappStatusCard } from '@/components/integrations/whatsapp-status-card';
import { ModelStatusCard } from '@/components/model/model-status-card';
import { StaffDashboard } from '@/components/dashboard/staff-dashboard';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/lib/api';
import type { TeamRoster } from '@/lib/team';
import { useActivation } from '@/lib/dashboard/use-activation';
import { shouldShowFinishSetup } from '@/lib/dashboard/finish-setup';
import { knowledgeChecks } from '@/lib/dashboard/activation';
import { fetchAutomations } from '@/lib/flow/api';
import type { Automation } from '@/lib/flow/types';
import { cn } from '@/lib/utils';

type Period = 'today' | '7d' | '30d';

function ticketName(slotsJson: string): string {
  try {
    const o = JSON.parse(slotsJson || '{}') as Record<string, unknown>;
    return String(o.nama || o.name || '');
  } catch {
    return '';
  }
}

/** Ringkasan baris antrean: tanggal terbaca, jumlah tamu, dan malam. */
function ticketDetail(slotsJson: string, fmt: ReturnType<typeof useFmt>, guest: string, night: string): string {
  try {
    const o = JSON.parse(slotsJson || '{}') as Record<string, unknown>;
    const rawDate = typeof (o.tanggal ?? o.date) === 'string' ? String(o.tanggal ?? o.date) : '';
    const parts = [
      rawDate ? fmt.date(rawDate, { day: 'numeric', month: 'short', year: 'numeric' }) : '',
      o.pax ? `${o.pax} ${guest}` : '',
      o.malam ? `${o.malam} ${night}` : '',
    ];
    return parts.filter(Boolean).join(', ');
  } catch {
    return '';
  }
}

/** Meteran penyelesaian: donut 104 di desktop, split bar di ≤900px (CSS). */
function CompletionRing({ pct, caption }: { pct: number | null; caption: string }) {
  const size = 104;
  const stroke = 10;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const value = pct == null ? 0 : Math.min(100, Math.max(0, pct));
  const dash = (value / 100) * circumference;
  return (
    <div className="donut-row">
      <div className="donut" style={{ width: size, height: size }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${caption} ${value}%`}>
          <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="hsl(var(--secondary))" strokeWidth={stroke} />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="hsl(var(--chart-1))"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${dash} ${circumference - dash}`}
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        </svg>
        <span className="donut__value">
          {pct == null ? '-' : `${value}%`}
          <span className="donut__caption">{caption}</span>
        </span>
      </div>
    </div>
  );
}

export default function DashboardPage() {
  const { t, locale } = useT();
  const fmt = useFmt();
  const v3 = t.dashboard.v3;
  const opsCopy = t.dashboard.ops;
  const en = locale === 'en';

  const [period, setPeriod] = useState<Period>('7d');
  const range = period === '30d' ? '30d' : '7d';
  const analyticsQ = useAnalyticsSummary(range);
  const ticketsQ = useTickets();
  const activation = useActivation();
  const agentQ = useAgentMe();
  const callsQ = useCallsList({ limit: '4', source: 'elevenlabs' });
  const opsQ = useOpsState();
  const settingsQ = useBusinessSettings();
  const patchSettings = usePatchBusinessSettings();
  const integrationsQ = useIntegrations();
  const inboxQueueQ = useInboxQueue();
  const { waStatus, mode: waMode } = useWaStatus();
  // Staff share the one business but do not administer it. This tiny read also
  // feeds the install card, so the dashboard can show the right surface.
  const teamQ = useQuery({
    queryKey: ['team-roster'],
    queryFn: () => apiFetch<TeamRoster>('/api/team/members', { cache: 'no-store' }),
    retry: false,
    staleTime: 30_000,
  });

  const [openTicket, setOpenTicket] = useState<Ticket | null>(null);
  const [pauseOpen, setPauseOpen] = useState(false);
  const [pauseError, setPauseError] = useState('');
  const [hoverBar, setHoverBar] = useState<number | null>(null);

  // K21/K13: otomasi yang belum ditinjau, dibaca best-effort; gagal memuat tidak
  // boleh memblokir dashboard.
  const [automations, setAutomations] = useState<Automation[]>([]);
  useEffect(() => {
    let cancelled = false;
    void fetchAutomations()
      .then((autos) => {
        if (!cancelled && autos) setAutomations(autos.items);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const agentMe = agentQ.data;
  const analytics = analyticsQ.data;
  const settings = settingsQ.data;

  const draft = (agentMe?.draft ?? {}) as Record<string, unknown>;
  const published = agentMe?.provider_published_at;
  const tenantStatus = String(agentMe?.status || '');
  const suspended = tenantStatus === 'suspended';

  // Persona identity is deployment data in the OSS core (no catalogue table),
  // so the status panel names the agent, not a commercial persona card.
  const agentDisplayName = agentMe?.name || (en ? 'Agent' : 'Agen');
  const pillName = agentDisplayName;

  // Antrean = open + escalated dari /api/ops/state (satu sumber untuk strip,
  // daftar keputusan, dan badge rail). Server memotong tiap daftar di 100 baris.
  const opsOpen = (opsQ.data?.open_tickets ?? []) as Ticket[];
  const opsEscalated = (opsQ.data?.escalated ?? []) as Ticket[];
  const queue = [...opsEscalated, ...opsOpen];
  const truncated = opsOpen.length >= 100 || opsEscalated.length >= 100;
  const queueCount = opsQ.data ? `${queue.length}${truncated ? '+' : ''}` : null;

  const expired = tenantStatus === 'expired';
  const paused = settings?.agent_paused === true;
  const canPause = Boolean(published) && !expired && !suspended && typeof settings?.agent_paused === 'boolean';
  // A self-hosted install has no plan or credit balance to read: the channel is
  // linked once the agent is published, the WhatsApp session is live and the
  // operator has not paused the agent.
  const linkedWithSettings = Boolean(published) && !expired && !suspended && settings != null && !paused
    && waStatus === 'logged_in';

  const waNotConnected = waStatus === 'qr_pending' || waStatus === 'offline';
  const showFinishSetup = !teamQ.isPending && shouldShowFinishSetup({
    isStaff: teamQ.data?.actor?.role === 'staff',
    setup: activation.setup,
    status: activation.status,
    waStatus,
    connected: integrationsQ.data?.whatsapp?.connected === true,
    currentLabel: activation.current?.labelKey ?? null,
  });
  const finishSetupKind = activation.setup ? 'setup' : 'connect';
  const finishSetupHref = activation.setup ? '/start/whatsapp' : '/connect';

  const statusView = expired
    ? { tone: 'danger', label: v3.statusExpired }
    : suspended
      ? { tone: 'neutral', label: v3.statusSuspended }
      : !published
        ? { tone: 'neutral', label: v3.pillDraft.replace('{name}', pillName) }
        : paused
          ? { tone: 'warning', label: v3.statusPaused }
          : linkedWithSettings
            ? { tone: 'success', label: waMode === 'coexistence' ? v3.pillChatLinked : v3.pillLinked }
            : waStatus === 'logged_in'
              ? { tone: 'neutral', label: v3.statusChecking }
              : waStatus === 'unknown' || waStatus === 'loading'
                ? { tone: 'neutral', label: v3.statusChecking }
                : { tone: 'warning', label: v3.pillWaiting.replace('{name}', pillName) };

  // --- Data periode ---------------------------------------------------------
  // "Hari ini" memakai ember tanggal terakhir dari respons 7 hari; rincian
  // permintaan dan durasi tidak tersedia per hari, jadi sel itu jujur "—".
  const todayKey = new Date().toISOString().slice(0, 10);
  const days = useMemo(() => {
    const rows = analytics?.per_hari ?? [];
    if (period === 'today') {
      const match = rows.find((r) => String(r.tanggal).slice(0, 10) === todayKey);
      return match ? [match] : [];
    }
    return rows;
  }, [analytics, period, todayKey]);

  const maxCalls = Math.max(1, ...days.map((d) => Number(d.panggilan ?? 0)));
  const totals = period === 'today'
    ? {
        calls: days.reduce((sum, d) => sum + Number(d.panggilan ?? 0), 0),
        answered: days.reduce((sum, d) => sum + Number(d.terjawab ?? 0), 0),
      }
    : { calls: analytics?.total_panggilan ?? null, answered: analytics?.terjawab ?? null };
  const requestsValue = period === 'today' ? null : (analytics?.reservasi_dibuat ?? null);
  const avgValue = period === 'today' ? null : (analytics?.durasi_rata_rata_s ?? null);
  const completionPct = totals.calls && totals.answered != null && totals.calls > 0
    ? Math.round((totals.answered / totals.calls) * 100)
    : null;

  const readiness = agentMe?.readiness ?? [];
  const readinessDone = readiness.filter((r) => r.done).length;

  const knowledgeItems = knowledgeChecks(draft as Record<string, unknown>, activation.knowledgeCount);
  const knowledgeDone = knowledgeItems.filter((i) => i.done).length;
  const kb = (draft.kb_basic ?? {}) as Record<string, unknown>;
  const knowledgeLabels: Record<string, string> = {
    hours: kb.business_hours ? (en ? `Service hours: ${String(kb.business_hours)}` : `Jam layanan: ${String(kb.business_hours)}`) : (en ? 'Service hours' : 'Jam layanan'),
    services: en ? 'Services offered' : 'Layanan yang ditawarkan',
    docs: en ? 'Supporting documents' : 'Dokumen pendukung',
  };
  const pendingReview = automations.filter((a) => a.status === 'draft');
  const recentCalls = callsQ.data?.items ?? [];

  const failedQueries = [analyticsQ, settingsQ].filter((q) => q.isError && q.data === undefined);

  function setPaused(next: boolean) {
    setPauseError('');
    patchSettings.mutate({ agent_paused: next }, {
      onSuccess: () => {
        setPauseOpen(false);
        toast.success(next ? v3.pauseDone : v3.resumeDone);
      },
      onError: (e) => {
        const msg = apiErrorMessage(e, t.common.httpError);
        if (next) setPauseError(msg);
        else toast.error(msg);
      },
    });
  }

  if (activation.loading && !agentQ.isError) return <ConsoleSkeleton label={opsCopy.loadingLabel} />;
  if (teamQ.data?.actor?.role === 'staff') return <StaffDashboard business={teamQ.data.business} />;
  if (activation.setup) {
    return (
      <div id="dash-overview" className="min-w-0 w-full scroll-mt-4 space-y-5">
        {showFinishSetup ? <FinishSetupReminder kind={finishSetupKind} href={finishSetupHref} /> : null}
        <InstallBusinessCard />
        <ModelStatusCard />
        <SetupGuide hasDraftAutomations={pendingReview.length > 0} reminderPrimary={showFinishSetup} />
      </div>
    );
  }

  // 503 / gagal total: dua panel ringkas + ilustrasi, bukan layar kosong.
  if (agentQ.isError && failedQueries.length > 0) {
    return (
      <ConsoleState
        kind="empty"
        testId="dash-error"
        title={opsCopy.errorTitle}
        body={opsCopy.errorBody}
        primary={{ label: opsCopy.retry, onClick: () => { void agentQ.refetch(); failedQueries.forEach((q) => void q.refetch()); } }}
        secondary={{ label: t.common.nav.items.whatsapp, href: '/connect' }}
      />
    );
  }

  const primaryHref = !published ? '/agents/config' : waNotConnected ? '/connect' : queue.length > 0 ? '/reservations' : '/agents/uji';
  const primaryLabel = !published
    ? v3.publishAgent
    : waNotConnected
      ? v3.connectWa
      : queue.length > 0
        ? v3.reviewQueue.replace('{n}', String(queueCount))
        : v3.testCall;

  const periodButtons: { key: Period; label: string }[] = [
    { key: 'today', label: opsCopy.periodToday },
    { key: '7d', label: opsCopy.period7d },
    { key: '30d', label: opsCopy.period30d },
  ];

  const connectedWhatsApp = integrationsQ.data?.whatsapp?.connected === true;
  const channelRows: { key: string; label: string; value: string; bar: number | null }[] = [];
  if (totals.calls != null) {
    channelRows.push({
      key: 'voice',
      label: opsCopy.channelVoice,
      value: opsCopy.channelCalls.replace('{n}', fmt.num(totals.calls)),
      bar: maxCalls > 0 ? Math.min(100, Math.round((Number(totals.calls) / Math.max(1, Number(totals.calls))) * 100)) : null,
    });
  }
  if (connectedWhatsApp) {
    channelRows.push({
      key: 'wa',
      label: opsCopy.channelWhatsApp,
      value: inboxQueueQ.data ? (en ? `${inboxQueueQ.data} waiting` : `${inboxQueueQ.data} menunggu`) : (en ? 'Connected' : 'Terhubung'),
      bar: null,
    });
  }

  const hovered = hoverBar != null ? days[hoverBar] : null;
  const readout = hovered
    ? opsCopy.readout
        .replace('{date}', fmt.date(hovered.tanggal, { day: 'numeric', month: 'short' }))
        .replace('{calls}', fmt.num(Number(hovered.panggilan ?? 0)))
        .replace('{answered}', fmt.num(Number(hovered.terjawab ?? 0)))
    : (en ? `Swipe over a bar to see that day` : 'Arahkan ke batang untuk melihat angka harian');

  return (
    <div className="min-w-0 w-full space-y-5">
      {/* Kepala konteks operasional + pemilih periode */}
      <div className="page-head scroll-mt-4" id="dash-overview">
        <div className="page-head__text">
          <h2 className="page-head__title">
            {agentMe?.name || v3.businessFallback}
          </h2>
          <p className="page-head__sub">{opsCopy.contextLine}</p>
        </div>
        <div className="page-head__actions">
          <div className="segmented" role="group" aria-label={opsCopy.periodLabel}>
            {periodButtons.map((button) => (
              <button
                key={button.key}
                type="button"
                className="segmented__btn"
                aria-pressed={period === button.key}
                onClick={() => setPeriod(button.key)}
              >
                {button.label}
              </button>
            ))}
          </div>
          {canPause ? (
            <button
              type="button"
              className="btn"
              disabled={patchSettings.isPending}
              onClick={() => (paused ? setPaused(false) : setPauseOpen(true))}
              data-testid="dash-pause"
            >
              {paused ? v3.resume : v3.pause}
            </button>
          ) : null}
          {agentMe && !showFinishSetup ? (
            <Link href={primaryHref} className="btn btn--primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:translate-y-px" data-testid="dash-primary">{primaryLabel}</Link>
          ) : null}
        </div>
      </div>

      {showFinishSetup ? <FinishSetupReminder kind={finishSetupKind} href={finishSetupHref} /> : null}

      <InstallBusinessCard />

      <div id="dash-channels" className="grid w-full scroll-mt-4 gap-4 lg:grid-cols-2">
        <WhatsappStatusCard showAction={!showFinishSetup} />
        <ModelStatusCard />
      </div>

      <Dialog
        open={pauseOpen}
        onOpenChange={(open) => {
          if (open || patchSettings.isPending) return;
          setPauseOpen(false);
          setPauseError('');
        }}
      >
        <DialogContent className="sm:max-w-[480px]">
          <DialogHeader>
            <DialogTitle>{v3.pauseTitle}</DialogTitle>
            <DialogDescription className="sr-only">{v3.pauseDesc}</DialogDescription>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">{v3.pauseDesc}</p>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed">
            {v3.pauseEffects.map((line) => <li key={line}>{line}</li>)}
          </ul>
          {pauseError ? <p role="alert" className="mt-3 text-sm text-[hsl(var(--destructive))]">{pauseError}</p> : null}
          <DialogFooter className="gap-2">
            <Button variant="outline" className="min-h-11" disabled={patchSettings.isPending} onClick={() => { setPauseOpen(false); setPauseError(''); }}>
              {t.common.actions.cancel}
            </Button>
            <Button className="min-h-11" loading={patchSettings.isPending} onClick={() => setPaused(true)}>
              {v3.pause}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <TicketDrawer ticket={openTicket} onClose={() => setOpenTicket(null)} />

      {failedQueries.length > 0 ? (
        <div role="alert" className="panel panel-pad flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm">{apiErrorMessage(failedQueries[0].error, t.common.httpError)}</p>
          <button type="button" className="btn btn--sm" onClick={() => failedQueries.forEach((q) => void q.refetch())}>
            {opsCopy.retry}
          </button>
        </div>
      ) : null}

      {/* Strip KPI: satu panel, empat kolom berpemisah vertikal (ledger di mobile) */}
      <section className="kpi-strip" aria-label={opsCopy.contextLine} data-testid="dash-kpi">
        <Link href="/calls" className="kpi">
          <span className="kpi__label">{opsCopy.kpiCalls}</span>
          <span className="kpi__value">{analytics ? fmt.num(Number(totals.calls ?? 0)) : '-'}</span>
          <span className="kpi__meta">{periodButtons.find((p) => p.key === period)?.label}</span>
        </Link>
        <Link href="/calls" className="kpi">
          <span className="kpi__label">{opsCopy.kpiAnswered}</span>
          <span className="kpi__value">{analytics ? fmt.num(Number(totals.answered ?? 0)) : '-'}</span>
          <span className="kpi__meta">{periodButtons.find((p) => p.key === period)?.label}</span>
        </Link>
        <Link href="/reservations" className="kpi">
          <span className="kpi__label">{opsCopy.kpiRequests}</span>
          <span className="kpi__value">{requestsValue == null ? '-' : fmt.num(requestsValue)}</span>
          <span className="kpi__meta">{queueCount ? `${queueCount} ${en ? 'in queue' : 'di antrean'}` : opsCopy.kpiEmpty}</span>
        </Link>
        <div className="kpi">
          <span className="kpi__label">{opsCopy.kpiAvg}</span>
          <span className="kpi__value">{avgValue == null ? '-' : fmt.duration(avgValue)}</span>
          <span className="kpi__meta">{avgValue == null ? opsCopy.kpiEmpty : periodButtons.find((p) => p.key === period)?.label}</span>
        </div>
      </section>

      {/* Grid utama 60/40 di atas lipatan: seimbang kiri-kanan tanpa celah kosong */}
      <div className="grid-split">
        <section className="panel" data-testid="dash-decisions">
          <div className="panel-head">
            <div className="panel-head__text">
              <h2 className="panel-title">{opsCopy.decisionTitle}</h2>
              <p className="panel-sub">
                {queueCount ? opsCopy.decisionSub.replace('{n}', String(queueCount)) : opsCopy.decisionEmpty}
              </p>
            </div>
            <Link href="/reservations" className="btn btn--quiet btn--sm">
              {t.dashboard.board.viewAll}
            </Link>
          </div>
          <div className="panel-body">
            {opsQ.isPending ? (
              <div className="panel-pad space-y-2">
                <span className="skeleton skeleton--row" style={{ display: 'block' }} />
                <span className="skeleton skeleton--row" style={{ display: 'block' }} />
                <span className="skeleton skeleton--row" style={{ display: 'block' }} />
              </div>
            ) : opsQ.isError ? (
              <div className="panel-pad flex flex-wrap items-center gap-3">
                <p role="alert" className="text-sm">{apiErrorMessage(opsQ.error, t.common.httpError)}</p>
                <button type="button" className="btn btn--sm" onClick={() => void opsQ.refetch()}>{opsCopy.retry}</button>
              </div>
            ) : queue.length === 0 ? (
              <div className="empty-state">
                <h3 className="empty-state__title">{opsCopy.decisionEmpty}</h3>
                <p className="empty-state__desc">{opsCopy.decisionEmptyBody}</p>
              </div>
            ) : (
              queue.slice(0, 5).map((ticket) => (
                <div className="list-row" key={`${ticket.id}`}>
                  <div className="list-row__main">
                    <span className="list-row__title">{ticketName(ticket.slots_json) || t.dashboard.board.untitled}</span>
                    <span className="list-row__meta">
                      {ticketDetail(ticket.slots_json, fmt, t.dashboard.board.pax, t.dashboard.board.nights) || t.dashboard.board.needsDecision}
                    </span>
                  </div>
                  <div className="list-row__aside">
                    {ticket.status === 'escalated' ? (
                      <span className="pill" data-tone="warning">{t.dashboard.board.escalated}</span>
                    ) : null}
                    <button type="button" className="btn btn--sm" onClick={() => setOpenTicket(ticket)}>
                      {opsCopy.review}
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
          {queue.length > 5 ? (
            <div className="panel-foot">
              <span className="text-xs text-muted-foreground">
                {en ? `${queue.length - 5} more in the queue` : `${queue.length - 5} lainnya di antrean`}
              </span>
              <Link href="/reservations" className="btn btn--quiet btn--sm">{t.dashboard.board.viewAll}</Link>
            </div>
          ) : null}
        </section>

        <section className="panel" data-testid="dash-agent-status">
          <div className="panel-head">
            <div className="panel-head__text">
              <h2 className="panel-title">{opsCopy.agentTitle}</h2>
              <p className="panel-sub">{agentDisplayName}</p>
            </div>
            <span className="pill" data-tone={statusView.tone} role="status">{statusView.label}</span>
          </div>
          <div className="panel-body">
            <div className="panel-pad" style={{ paddingBottom: 'var(--space-2)' }}>
              <div className="flex items-baseline justify-between gap-3">
                <p className="text-xs font-medium text-muted-foreground">{opsCopy.readinessTitle}</p>
                <p className="text-xs text-muted-foreground vn-tnum">
                  {opsCopy.readinessDone.replace('{done}', String(readinessDone)).replace('{total}', String(readiness.length))}
                </p>
              </div>
            </div>
            {readiness.length === 0 ? (
              <p className="panel-pad text-sm text-muted-foreground">{en ? 'Readiness isn’t available yet.' : 'Kesiapan belum tersedia.'}</p>
            ) : (
              <ul className="panel-body" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                {readiness.map((item) => (
                  <li className="list-row" key={item.id} style={{ minHeight: 44 }}>
                    <span className="list-row__main">
                      <span className={cn('text-sm', item.done ? 'text-foreground' : 'text-muted-foreground')}>{item.label}</span>
                    </span>
                    <span className="pill" data-tone={item.done ? 'success' : 'neutral'}>
                      {item.done ? (en ? 'Ready' : 'Siap') : (en ? 'Not yet' : 'Belum')}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="panel-foot">
            {canPause ? (
              <button
                type="button"
                className="btn btn--quiet btn--sm"
                disabled={patchSettings.isPending}
                onClick={() => (paused ? setPaused(false) : setPauseOpen(true))}
              >
                {paused ? v3.resume : v3.pause}
              </button>
            ) : <span />}
            <Link href="/agents/config" className="btn btn--sm">{en ? 'Open Agent Studio' : 'Buka Agent Studio'}</Link>
          </div>
        </section>
      </div>

      {/* Baris visualisasi data */}
      <div className="grid-split">
        <section className="panel" data-testid="dash-volume">
          <div className="panel-head">
            <div className="panel-head__text">
              <h2 className="panel-title">{opsCopy.volumeTitle}</h2>
              <p className="panel-sub" aria-live="polite">{readout}</p>
            </div>
            <div className="legend">
              <span className="legend__item"><span className="swatch" data-series="1" aria-hidden />{opsCopy.seriesCalls}</span>
              <span className="legend__item"><span className="swatch" data-series="2" aria-hidden />{opsCopy.seriesAnswered}</span>
            </div>
          </div>
          <div className="panel-pad">
            {analyticsQ.isPending ? (
              <span className="skeleton skeleton--block" style={{ display: 'block' }} />
            ) : analyticsQ.isError ? (
              <div className="flex flex-wrap items-center gap-3">
                <p role="alert" className="text-sm">{apiErrorMessage(analyticsQ.error, t.common.httpError)}</p>
                <button type="button" className="btn btn--sm" onClick={() => void analyticsQ.refetch()}>{opsCopy.retry}</button>
              </div>
            ) : days.length === 0 ? (
              <p className="text-sm text-muted-foreground">{opsCopy.chartEmpty}</p>
            ) : (
              <div className="chart">
                <div className="chart__axis" aria-hidden>
                  <span>{fmt.num(maxCalls)}</span>
                  <span>{fmt.num(Math.round(maxCalls / 2))}</span>
                  <span>0</span>
                </div>
                <div>
                  <div className="chart__plot" role="img" aria-label={`${opsCopy.volumeTitle}: ${opsCopy.seriesCalls} ${fmt.num(Number(totals.calls ?? 0))}`}>
                    <div className="chart__grid" aria-hidden>
                      <span /><span /><span />
                    </div>
                    {days.map((day, index) => {
                      const calls = Number(day.panggilan ?? 0);
                      const answered = Number(day.terjawab ?? 0);
                      const height = (value: number) => `${Math.max(2, Math.round((value / maxCalls) * 100))}%`;
                      return (
                        <button
                          type="button"
                          key={`${day.tanggal}-${index}`}
                          className="chart__col"
                          onMouseEnter={() => setHoverBar(index)}
                          onMouseLeave={() => setHoverBar(null)}
                          onFocus={() => setHoverBar(index)}
                          onBlur={() => setHoverBar(null)}
                          aria-label={opsCopy.readout
                            .replace('{date}', fmt.date(day.tanggal, { day: 'numeric', month: 'short' }))
                            .replace('{calls}', fmt.num(calls))
                            .replace('{answered}', fmt.num(answered))}
                        >
                          <span className="chart__bar" data-series="1" style={{ height: height(calls) }} />
                          <span className="chart__bar" data-series="2" style={{ height: height(answered) }} />
                        </button>
                      );
                    })}
                  </div>
                  <div className="chart__xlabels" aria-hidden>
                    {days.map((day, index) => (
                      <span key={`${day.tanggal}-label-${index}`}>
                        {days.length > 14 && index % 5 !== 0 ? '' : fmt.date(day.tanggal, { day: 'numeric', month: 'short' })}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>

        <section className="panel" data-testid="dash-completion">
          <div className="panel-head">
            <div className="panel-head__text">
              <h2 className="panel-title">{opsCopy.completionTitle}</h2>
              <p className="panel-sub">{periodButtons.find((p) => p.key === period)?.label}</p>
            </div>
          </div>
          <div className="panel-pad space-y-4">
            {completionPct == null ? (
              <p className="text-sm text-muted-foreground">{opsCopy.completionEmpty}</p>
            ) : (
              <>
                <CompletionRing pct={completionPct} caption={opsCopy.completionCaption} />
                <div className="split-bar">
                  <div className="split-bar__track" aria-hidden>
                    <span className="split-bar__seg" data-series="1" style={{ width: `${completionPct}%` }} />
                    <span className="split-bar__seg" data-series="2" style={{ width: `${100 - completionPct}%` }} />
                  </div>
                  <div className="flex items-baseline justify-between text-xs text-muted-foreground">
                    <span>{opsCopy.seriesAnswered} {fmt.num(Number(totals.answered ?? 0))}</span>
                    <span>{opsCopy.seriesCalls} {fmt.num(Number(totals.calls ?? 0))}</span>
                  </div>
                </div>
              </>
            )}

            <div className="space-y-2">
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="panel-title" style={{ fontSize: 'var(--text-sm)' }}>{opsCopy.channelsTitle}</h3>
                <Link href="/inbox" className="btn btn--quiet btn--sm">{opsCopy.openInbox}</Link>
              </div>
              {channelRows.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  {opsCopy.channelsEmpty}{' '}
                  <Link href="/connect" className="underline">{t.common.nav.items.whatsapp}</Link>
                </p>
              ) : (
                <ul className="channel-list">
                  {channelRows.map((row) => (
                    <li className="channel-row" key={row.key}>
                      <span className="channel-row__name">{row.label}</span>
                      <span className="channel-row__value">{row.value}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </section>
      </div>

      {/* Pekerjaan turunan: aktivitas, pengetahuan, otomasi, janji. */}
      <div className="grid-2">
        <section className="panel scroll-mt-4" id="dash-activity" data-testid="dash-activity">
          <div className="panel-head">
            <div className="panel-head__text">
              <h2 className="panel-title">{v3.activityTitle}</h2>
            </div>
            <Link href="/calls" className="btn btn--quiet btn--sm">{v3.allCalls}</Link>
          </div>
          <div className="panel-body">
            {!callsQ.data ? (
              <div className="panel-pad space-y-2">
                {callsQ.isError ? (
                  <div className="flex flex-wrap items-center gap-3">
                    <p role="alert" className="text-sm">{apiErrorMessage(callsQ.error, t.common.httpError)}</p>
                    <button type="button" className="btn btn--sm" onClick={() => void callsQ.refetch()}>{opsCopy.retry}</button>
                  </div>
                ) : (
                  <><span className="skeleton skeleton--row" style={{ display: 'block' }} /><span className="skeleton skeleton--row" style={{ display: 'block' }} /></>
                )}
              </div>
            ) : recentCalls.length === 0 ? (
              <div className="empty-state" data-testid="activity-empty">
                <span aria-hidden className="grid size-12 place-items-center rounded-full bg-[hsl(var(--accent))] text-[hsl(var(--accent-foreground))]">
                  <PhoneCall size={20} />
                </span>
                <h3 className="empty-state__title">{v3.activityEmptyTitle}</h3>
                <p className="empty-state__desc">{published ? v3.activityEmptyBody : v3.activityEmptyDraft}</p>
                <Link href="/agents/uji" className="btn btn--primary">{v3.testAgent}</Link>
              </div>
            ) : (
              recentCalls.slice(0, 4).map((call) => (
                <Link href={`/calls?call=${call.call_id}`} className="list-row" key={call.call_id}>
                  <div className="list-row__main">
                    <span className="list-row__title">{call.caller || v3.unknownCaller}</span>
                    <span className="list-row__meta">
                      {(call.turns || 0) > 0 ? v3.turns.replace('{n}', String(call.turns)) : v3.noConversation}
                    </span>
                  </div>
                  <span className="list-row__aside text-xs text-muted-foreground">{fmt.dateTime(call.started_at)}</span>
                </Link>
              ))
            )}
          </div>
        </section>

        <div className="space-y-4">
          <section className="panel scroll-mt-4" id="dash-usage" data-testid="dash-usage">
            <div className="panel-head">
              <div className="panel-head__text">
                <h2 className="panel-title">{v3.usageTitle}</h2>
                <p className="panel-sub">{v3.usageSub}</p>
              </div>
            </div>
            <div className="panel-body">
              <div className="list-row">
                <span className="list-row__main"><span className="text-sm">{v3.usageCalls}</span></span>
                <span className="list-row__aside vn-tnum text-sm">{analytics ? fmt.num(Number(totals.calls ?? 0)) : '\u2014'}</span>
              </div>
              <div className="list-row">
                <span className="list-row__main"><span className="text-sm">{v3.usageAnswered}</span></span>
                <span className="list-row__aside vn-tnum text-sm">{analytics ? fmt.num(Number(totals.answered ?? 0)) : '\u2014'}</span>
              </div>
              <div className="list-row">
                <span className="list-row__main"><span className="text-sm">{v3.usageAvg}</span></span>
                <span className="list-row__aside vn-tnum text-sm">
                  {typeof avgValue === 'number' ? opsCopy.kpiSeconds.replace('{n}', String(Math.round(avgValue))) : '\u2014'}
                </span>
              </div>
              <p className="panel-foot px-1 text-xs leading-relaxed text-muted-foreground" data-testid="dash-usage-limit">
                {v3.usageLimitNote}
              </p>
            </div>
          </section>

          {published ? (
            <section className="panel" data-testid="dash-knowledge-gap">
              <div className="panel-head">
                <div className="panel-head__text">
                  <h2 className="panel-title">{t.dashboard.checklist.knowledge}</h2>
                  <p className="panel-sub">{knowledgeDone} / {knowledgeItems.length}</p>
                </div>
                {knowledgeDone < knowledgeItems.length ? (
                  <Link href="/knowledge" className="btn btn--sm">{v3.knowledgeCta}</Link>
                ) : null}
              </div>
              <div className="panel-body">
                {knowledgeItems.map((item) => (
                  <div className="list-row" key={item.key} style={{ minHeight: 40 }}>
                    <span className="list-row__main">
                      <span className={cn('text-sm', item.done ? 'text-foreground' : 'text-muted-foreground')}>
                        {knowledgeLabels[item.key]}
                      </span>
                    </span>
                    <span className="pill" data-tone={item.done ? 'success' : 'neutral'}>
                      {item.done ? (en ? 'Filled' : 'Terisi') : (en ? 'Empty' : 'Kosong')}
                    </span>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          {pendingReview.length > 0 ? (
            <section className="panel" data-testid="dash-automation-review">
              <div className="panel-head">
                <div className="panel-head__text">
                  <h2 className="panel-title">{t.dashboard.automationReview.title}</h2>
                  <p className="panel-sub">{t.dashboard.automationReview.body}</p>
                </div>
              </div>
              <div className="panel-foot">
                <span className="text-xs text-muted-foreground">
                  {pendingReview.slice(0, 3).map((a) => (a.draft.name || a.live.name || (en ? 'Untitled' : 'Tanpa nama')) as string).join(', ')}
                  {pendingReview.length > 3 ? `, +${pendingReview.length - 3}` : ''}
                </span>
                <Link href="/automations" className="btn btn--sm">{t.dashboard.automationReview.cta}</Link>
              </div>
            </section>
          ) : null}
        </div>
      </div>

      <PromiseQueue />
      <PromiseMetrics />

      {!published && (
        <section className="panel">
          <div className="empty-state" data-testid="board-empty">
            <EmptyState
              icon={InboxIcon}
              className="shadow-none"
              title={t.dashboard.board.emptyTitle}
              description={waNotConnected ? t.dashboard.board.emptyBodyWa : t.dashboard.board.emptyBody}
              action={
                <Link href="/agents/config" className="btn btn--primary">{v3.publishAgent}</Link>
              }
            />
          </div>
        </section>
      )}
    </div>
  );
}
