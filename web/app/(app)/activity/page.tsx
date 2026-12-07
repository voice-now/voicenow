'use client';

import { useMemo, useRef, useState } from 'react';
import { History } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { EmptyState } from '@/components/ui/empty-state';
import { ErrorState } from '@/components/ui/error-state';
import { SectionHead } from '@/components/vn/section-head';
import type { ActivityDict } from '@/lib/i18n/dictionaries/activity.id';
import type { CommonDict } from '@/lib/i18n/dictionaries/common.id';
import { apiErrorMessage } from '@/lib/i18n/errors';
import { useFmt } from '@/lib/i18n/use-fmt';
import { useT } from '@/lib/i18n/use-t';
import { AUDIT_CATEGORIES, useAuditEvents, type AuditCategory, type AuditEvent } from '@/lib/queries';

type Fmt = ReturnType<typeof useFmt>;

/** Kunci dari server: hanya milik map sendiri yang dipakai (bukan "constructor" dsb.). */
function pick(map: Record<string, string>, key: unknown): string | null {
  return typeof key === 'string' && Object.prototype.hasOwnProperty.call(map, key) ? map[key] : null;
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value.trim() : null;
}

function fill(template: string, vars: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (match, key: string) => vars[key] ?? match);
}

/** Label aksi, target terbaca, dan ringkasan detail — tanpa id teknis (UUID) ke pengguna. */
function describe(ev: AuditEvent, a: ActivityDict, common: CommonDict, fmt: Fmt) {
  const d = ev.detail ?? {};
  const raw = ev.target ?? '';
  const sep = raw.indexOf(':');
  const kind = sep > 0 ? raw.slice(0, sep) : '';
  const ref = sep > 0 ? raw.slice(sep + 1) : '';
  const title = text(d.title) ?? text(d.name);

  let target: string | null = null;
  if ((kind === 'ticket' || kind === 'reservation') && ref) target = fill(a.target.reservation, { id: ref });
  else if (kind === 'template') target = title ? `“${title}”` : ref ? fill(a.target.template, { id: ref }) : null;
  else if (kind === 'document' && title) target = `“${title}”`;

  const parts: string[] = [];
  const status = text(d.status);
  if (ev.action === 'kb.add') {
    if (status === 'FAILED') parts.push(a.detail.unreadable);
  } else if (status) {
    const label = pick(common.ticketStatus, status) ?? pick(common.reservationStatus, status);
    if (label) parts.push(fill(a.detail.status, { value: label }));
  }
  for (const label of [pick(a.detail.outcome, d.outcome), pick(a.detail.messageKind, d.action),
    pick(a.detail.billingKind, d.kind)]) {
    if (label) parts.push(label);
  }
  const plan = pick(a.detail.planNames, d.plan_code);
  if (plan) parts.push(fill(a.detail.plan, { plan }));
  const cycle = pick(a.detail.billingCycle, d.billing_cycle);
  if (cycle) parts.push(cycle);
  if (Array.isArray(d.fields)) {
    const names = d.fields.map((f) => pick(a.detail.fieldNames, f)).filter((n): n is string => !!n);
    if (names.length) parts.push(fill(a.detail.fields, { value: names.join(', ') }));
  }
  if (ev.action.startsWith('export.') && typeof d.rows === 'number') parts.push(fill(a.detail.rows, { count: fmt.num(d.rows) }));

  return { action: pick(a.actions, ev.action) ?? a.actionFallback, target, detail: parts.join(' · ') || null };
}

/** Kelompok per hari kalender perangkat; daftar sudah urut terbaru dulu dari server. */
function groupByDay(events: AuditEvent[], fmt: Fmt) {
  const days: { key: string; label: string; events: AuditEvent[] }[] = [];
  for (const ev of events) {
    const key = fmt.date(ev.created_at, { year: 'numeric', month: '2-digit', day: '2-digit' });
    const last = days[days.length - 1];
    if (last && last.key === key) last.events.push(ev);
    else days.push({ key, label: fmt.date(ev.created_at, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }), events: [ev] });
  }
  return days;
}

export default function ActivityPage() {
  const { t } = useT();
  const a = t.activity;
  const fmt = useFmt();
  const [category, setCategory] = useState<AuditCategory | undefined>(undefined);
  const log = useAuditEvents(category);
  const events = useMemo(() => log.data?.pages.flatMap((p) => p.events) ?? [], [log.data]);
  const days = useMemo(() => groupByDay(events, fmt), [events, fmt]);
  const failedFirstPage = log.isError && !log.data;
  // Tombol "Muat lebih banyak" hilang setelah halaman terakhir: fokus pindah ke penutup daftar.
  const endRef = useRef<HTMLParagraphElement>(null);
  const loadMore = () =>
    log.fetchNextPage().then((r) => {
      if (!r.isError && !r.hasNextPage) setTimeout(() => endRef.current?.focus(), 0);
    });

  return (
    <div className="min-w-0 space-y-4 xl:space-y-5">
      <p className="text-sm text-muted-foreground">{a.subtitle}</p>

      <Card className="min-w-0 shadow-none">
        <CardContent className="min-w-0 space-y-4 p-5 xl:p-6">
          <SectionHead icon={History} title={a.listTitle} sub={a.listSub} />

          <div role="group" aria-label={a.filterLabel} className="flex flex-wrap gap-2">
            {(['all', ...AUDIT_CATEGORIES] as const).map((key) => {
              const active = (category ?? 'all') === key;
              return (
                <button
                  key={key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setCategory(key === 'all' ? undefined : key)}
                  className={`min-h-11 whitespace-nowrap rounded-full border px-3 text-xs font-medium [@media(pointer:fine)]:min-h-8 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 ${active ? 'border-primary bg-success-soft text-brand-strong' : 'bg-background hover:bg-accent'}`}
                >
                  {a.categories[key]}
                </button>
              );
            })}
          </div>

          {/* Selalu terpasang agar perubahan jumlah (filter / muat lebih) diumumkan. */}
          <p className="sr-only" aria-live="polite">
            {log.isPending ? a.loadingLabel : failedFirstPage ? '' : fill(a.countShown, { count: fmt.num(events.length) })}
          </p>

          {log.isPending ? (
            <div className="space-y-2" aria-hidden="true">
              {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-9 w-full" />)}
            </div>
          ) : failedFirstPage ? (
            <ErrorState message={apiErrorMessage(log.error, t.common.httpError)} onRetry={() => log.refetch()} />
          ) : events.length === 0 ? (
            <EmptyState
              icon={History}
              title={category ? a.emptyFilteredTitle : a.emptyTitle}
              description={category ? a.emptyFilteredBody : a.emptyBody}
              action={category ? (
                <Button className="min-h-11 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" onClick={() => setCategory(undefined)}>{a.showAll}</Button>
              ) : undefined}
            />
          ) : (
            <>
              {log.isRefetchError ? (
                <ErrorState message={apiErrorMessage(log.error, t.common.httpError)} onRetry={() => log.refetch()} />
              ) : null}
              <div className="space-y-4">
                {days.map((day) => (
                  <section key={day.key} aria-label={day.label}>
                    <h3 className="mb-2 text-xs font-semibold text-muted-foreground">{day.label}</h3>
                    <ul className="divide-y divide-border rounded-md border">
                      {day.events.map((ev) => {
                        const view = describe(ev, a, t.common, fmt);
                        return (
                          <li key={ev.id} className="flex min-w-0 items-start gap-3 px-3.5 py-3 sm:px-4">
                            <time dateTime={ev.created_at} className="min-w-11 shrink-0 whitespace-nowrap pt-px text-xs text-muted-foreground vn-tnum">
                              {fmt.time(ev.created_at)}
                            </time>
                            <div className="min-w-0 flex-1 space-y-0.5">
                              <p className="text-sm [overflow-wrap:anywhere]">
                                <span className="font-medium">{view.action}</span>
                                {view.target ? <span className="text-muted-foreground"> · {view.target}</span> : null}
                              </p>
                              {view.detail ? <p className="text-xs text-muted-foreground [overflow-wrap:anywhere]">{view.detail}</p> : null}
                              <p className="text-xs text-muted-foreground [overflow-wrap:anywhere]">{ev.actor_email ?? a.ownerFallback}</p>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                ))}
              </div>
              <div className="flex flex-col items-center gap-2 pt-1">
                {log.isFetchNextPageError ? (
                  <p role="alert" className="text-center text-sm text-destructive">
                    {apiErrorMessage(log.error, t.common.httpError)}
                  </p>
                ) : null}
                {log.hasNextPage ? (
                  <Button className="min-h-11 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" loading={log.isFetchingNextPage} onClick={loadMore}>
                    {a.loadMore}
                  </Button>
                ) : (
                  <p ref={endRef} tabIndex={-1} className="text-center text-xs text-muted-foreground">{a.allShown}</p>
                )}
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
