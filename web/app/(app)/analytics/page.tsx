'use client';

import { SetupEmptyState } from '@/components/dashboard/setup-empty-state';
import { useMemo, useState } from 'react';
import Link from 'next/link';
import { BarChart3, CalendarCheck, Check, Clock, Lightbulb, Phone, PhoneIncoming, Users, Zap } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { KpiCard } from '@/components/vn/kpi-card';
import { ConsoleIllustration } from '@/components/vn/console-state';
import { SectionHead } from '@/components/vn/section-head';
import { useAnalyticsSummary } from '@/lib/queries';
import { useActivation } from '@/lib/dashboard/use-activation';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';

function pct(part: number, whole: number): string {
  if (!whole || whole <= 0) return '0%';
  return `${Math.round((part / whole) * 100)}%`;
}

export default function AnalyticsPage() {
  const { setup: setupPhase, loading: setupLoading } = useActivation();
  const { t } = useT();
  const fmt = useFmt();
  const dict = t.ops.analytics;
  const [range, setRange] = useState<'7d' | '30d'>('7d');
  const [mobilePanel, setMobilePanel] = useState<'volume' | 'outcome'>('volume');
  const { data, isPending, isError, isPlaceholderData, refetch } = useAnalyticsSummary(range);

  const weekdays = fmt.weekdays('short');
  const dayLabel = (iso: string): string => {
    const dt = new Date(iso.length <= 10 ? `${iso}T00:00:00` : iso);
    if (isNaN(dt.getTime())) return iso.slice(5);
    return `${weekdays[dt.getDay()]} ${dt.getDate()}`;
  };

  const bars = useMemo(() => {
    const days = data?.per_hari ?? [];
    const max = Math.max(1, ...days.map((d) => d.panggilan));
    const peakIdx = days.reduce((best, d, i) => (d.panggilan > (days[best]?.panggilan ?? -1) ? i : best), 0);
    return { days, max, peakIdx };
  }, [data]);

  const total = data?.total_panggilan ?? 0;
  const terjawab = data?.terjawab ?? 0;
  const tidakTerjawab = Math.max(0, total - terjawab);
  const peak = bars.days[bars.peakIdx];
  const showEmptyIllustration = !setupLoading && !isPlaceholderData && data?.total_panggilan === 0;

  // Empty state 17 Nov: selama tenant belum aktif, halaman kerja menunjuk ke langkah persiapan.
  if (setupPhase) return <SetupEmptyState kind="analytics" pageTitle={t.common.nav.items.analytics} />;

  return (
    <div className="space-y-4 xl:space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="text-sm text-muted-foreground">{dict.subtitle}</p>
        <Select value={range} onValueChange={(v) => setRange(v as '7d' | '30d')}>
          <SelectTrigger aria-label={dict.rangeLabel} className="w-[170px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="7d">{dict.range7}</SelectItem>
            <SelectItem value="30d">{dict.range30}</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {isPending ? (
        <div data-testid="kpi-grid" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-[118px] rounded-xl" />)}
        </div>
      ) : isError ? (
        <ErrorState message={dict.error} onRetry={() => refetch()} />
      ) : (
        <>
          <div data-testid="kpi-grid" aria-label={dict.kpiAria} className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <KpiCard icon={Phone} value={total} label={dict.kpi.total.replace('{n}', range === '7d' ? '7' : '30')} />
            <KpiCard icon={PhoneIncoming} value={`${terjawab} (${pct(terjawab, total)})`} label={dict.kpi.answered} />
            <KpiCard icon={Clock} value={fmt.duration(data?.durasi_rata_rata_s ?? 0)} label={dict.kpi.duration} />
            <KpiCard icon={CalendarCheck} value={data?.reservasi_dibuat ?? 0} label={dict.kpi.reservations} />
          </div>

          <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_360px] xl:gap-5">
            <div className="min-w-0 space-y-4 xl:space-y-5">
              <div className="flex gap-1 rounded-xl bg-secondary/60 p-1.5 min-[981px]:hidden" role="group" aria-label={dict.mobilePanelAria}>
                {(['volume', 'outcome'] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    data-testid={`analytics-panel-${m}`}
                    aria-pressed={mobilePanel === m}
                    onClick={() => setMobilePanel(m)}
                    className={`min-h-[44px] flex-1 rounded-md px-3 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 ${mobilePanel === m ? 'bg-card shadow-sm' : 'text-muted-foreground'}`}
                  >
                    {m === 'volume' ? dict.mobileVolume : dict.mobileOutcome}
                  </button>
                ))}
              </div>
              <div className={mobilePanel === 'outcome' ? 'max-[980px]:hidden' : undefined}>
              <Card className="shadow-none">
                <CardContent className="p-5 xl:p-6">
                  <SectionHead icon={BarChart3} title={dict.chart.title} sub={dict.chart.sub} className="mb-4" />
                  {bars.days.length === 0 ? (
                    <EmptyState
                      icon={BarChart3}
                      illustration={showEmptyIllustration ? <ConsoleIllustration kind="analytics" animate className="mb-4" /> : undefined}
                      title={dict.chart.emptyTitle}
                      description={dict.chart.emptyDesc}
                    />
                  ) : (
                    <div
                      role="img"
                      aria-label={dict.chart.aria.replace(
                        '{peak}',
                        bars.days.length > 0 ? dict.chart.peakCalls.replace('{n}', String(bars.days[bars.peakIdx]?.panggilan ?? 0)) : ''
                      )}
                      className="flex h-44 items-end gap-1.5 sm:gap-2"
                    >
                      {bars.days.map((d, i) => (
                        <div key={d.tanggal} className="flex min-w-0 flex-1 flex-col items-center justify-end gap-1 self-stretch" title={dict.chart.barTitle.replace('{date}', d.tanggal).replace('{calls}', String(d.panggilan)).replace('{answered}', String(d.terjawab))}>
                          <span className="text-[11px] font-medium text-muted-foreground">{d.panggilan}</span>
                          <div
                            className={`w-full max-w-10 rounded-t-md ${i === bars.peakIdx ? 'bg-primary' : 'bg-accent'}`}
                            style={{ height: `${Math.max(4, Math.round((d.panggilan / bars.max) * 100))}%` }}
                          />
                          <span className="truncate text-[11px] text-muted-foreground">{dayLabel(d.tanggal)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {bars.days.length > 0 ? (
                    <details className="mt-4">
                      <summary className="inline-flex min-h-[44px] cursor-pointer items-center text-[13px] font-semibold text-primary hover:underline">
                        {dict.chart.tableToggle}
                      </summary>
                      <div className="mt-2 overflow-x-auto rounded-md border border-border">
                        <table className="w-full min-w-[420px] text-[13px]">
                          <thead>
                            <tr className="bg-secondary/50 text-left text-xs text-muted-foreground">
                              <th scope="col" className="px-3 py-2 font-semibold">{dict.chart.colDate}</th>
                              <th scope="col" className="px-3 py-2 text-right font-semibold">{dict.chart.colCalls}</th>
                              <th scope="col" className="px-3 py-2 text-right font-semibold">{dict.chart.colAnswered}</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border">
                            {bars.days.map((d) => (
                              <tr key={d.tanggal}>
                                <td className="px-3 py-2">{dayLabel(d.tanggal)}</td>
                                <td className="px-3 py-2 text-right tabular-nums">{d.panggilan}</td>
                                <td className="px-3 py-2 text-right tabular-nums">{d.terjawab}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  ) : null}
                </CardContent>
              </Card>
              </div>

              <div className={mobilePanel === 'volume' ? 'max-[980px]:hidden' : undefined}>
              <Card className="shadow-none">
                <CardContent className="p-5 xl:p-6">
                  <SectionHead icon={Zap} title={dict.funnel.title} sub={dict.funnel.sub} className="mb-2" />
                  <div className="text-sm">
                    <div className="flex justify-between gap-4 border-b py-3"><span className="text-muted-foreground">{dict.funnel.received}</span><span className="font-medium">{total}</span></div>
                    <div className="flex justify-between gap-4 border-b py-3"><span className="text-muted-foreground">{dict.kpi.answered}</span><span className="font-medium">{terjawab} ({pct(terjawab, total)})</span></div>
                    <div className="flex justify-between gap-4 border-b py-3"><span className="text-muted-foreground">{dict.kpi.reservations}</span><span className="font-medium">{data?.reservasi_dibuat ?? 0} ({pct(data?.reservasi_dibuat ?? 0, total)})</span></div>
                    <div className="flex justify-between gap-4 border-b py-3"><span className="text-muted-foreground">{dict.funnel.escalated}</span><span className="font-medium">{data?.dialihkan ?? 0} ({pct(data?.dialihkan ?? 0, total)})</span></div>
                    <div className="flex justify-between gap-4 py-3"><span className="text-muted-foreground">{dict.funnel.missed}</span><span className="font-medium">{tidakTerjawab} ({pct(tidakTerjawab, total)})</span></div>
                  </div>
                </CardContent>
              </Card>
              </div>
            </div>

            <aside className="space-y-4 xl:space-y-5" aria-label={dict.asideAria}>
              <Card className="shadow-none">
                <CardContent className="p-5 xl:p-6">
                  <SectionHead icon={Lightbulb} title={dict.insight.title} className="mb-3" />
                  {total === 0 ? (
                    <p className="text-[13px] leading-5 text-muted-foreground">{dict.insight.empty}</p>
                  ) : (
                    <ul className="space-y-2.5 text-[13px] leading-5">
                      {peak && peak.panggilan > 0 ? (
                        <li className="flex gap-2">
                          <Check className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                          <span>{dict.insight.busiest.replace('{day}', dayLabel(peak.tanggal)).replace('{n}', String(peak.panggilan))}</span>
                        </li>
                      ) : null}
                      <li className="flex gap-2">
                        <Check className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                        <span>{dict.insight.answerRate
                          .replace('{pct}', pct(terjawab, total))
                          .replace('{tail}', terjawab === total && total > 0 ? dict.insight.answerRatePerfect : dict.insight.answerRateReview)}</span>
                      </li>
                      <li className="flex gap-2">
                        <Check className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
                        <span>{dict.insight.conversion.replace('{pct}', pct(data?.reservasi_dibuat ?? 0, total))}</span>
                      </li>
                    </ul>
                  )}
                </CardContent>
              </Card>
              <Card className="shadow-none">
                <CardContent className="p-5 xl:p-6">
                  <SectionHead icon={Users} title={dict.detail.title} sub={dict.detail.sub} className="mb-3" />
                  <Button variant="outline" className="min-h-11 w-full" asChild>
                    <Link href="/calls">{dict.detail.cta}</Link>
                  </Button>
                </CardContent>
              </Card>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
