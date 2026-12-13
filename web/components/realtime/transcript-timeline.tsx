'use client';

import { useEffect, useRef, useState } from 'react';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { toast } from 'sonner';
import { Copy, Download, ArrowDown } from 'lucide-react';
import type { RealtimeEvent } from '@/types/realtime';
import { cn } from '@/lib/utils';
import { useT } from '@/lib/i18n/use-t';
import type { OpsDict } from '@/lib/i18n/dictionaries/ops.id';

type TranscriptDict = OpsDict['transcript'];

// Jam transkrip sengaja bukan Intl: HH:MM:SS 24 jam sama di kedua bahasa dan
// formatnya ikut masuk ke file unduhan — harus stabil.
function formatTs(ts?: string) {
  if (!ts) return '';
  try {
    const d = new Date(ts);
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`;
  } catch {
    return '';
  }
}

function formatTsForFile(ts?: string) {
  return `[${formatTs(ts) || '00:00:00'}]`;
}

// LF-027: hanya tool jalur bisnis (src/tools.py TENANT_TOOL_NAMES) yang punya
// label — mencatat permintaan, meneruskan ke tim, mencari info. Agen tidak
// mengecek ketersediaan dan tidak menyambungkan panggilan ke staf.
const TOOL_KIND = new Map<string, 'record' | 'forward' | 'search'>([
  ['create_ticket', 'record'],
  ['escalate', 'forward'],
  ['search_business_info', 'search'],
]);

type ToolState = 'pending' | 'done' | 'failed';

function toolState(e: RealtimeEvent): ToolState {
  if (e.type === 'tool_call' && e.status === 'pending') return 'pending';
  return (e.result as { ok?: boolean } | undefined)?.ok === false ? 'failed' : 'done';
}

function toolLabel(e: RealtimeEvent, d: TranscriptDict): string {
  const kind = TOOL_KIND.get(String(e.name));
  if (!kind) return '';
  const state = toolState(e);
  const a = (e.args ?? {}) as Record<string, unknown>;
  if (kind === 'search') {
    const found = ((e.result as { results?: unknown[] } | undefined)?.results?.length ?? 0) > 0;
    const label = state === 'done' && !found ? d.tool.search.none : d.tool.search[state];
    return a.query ? `${label}: "${String(a.query)}"` : label;
  }
  if (kind === 'record' && state !== 'failed') {
    const tanggal = a.tanggal || a.date;
    // fungsi pengganti: teks dari ucapan bisa memuat "$&" yang jadi pola khusus String#replace
    const detail = [a.nama || a.name, tanggal && d.tool.date.replace('{v}', () => String(tanggal)), a.pax && `${String(a.pax)} ${d.tool.guests}`]
      .filter(Boolean)
      .join(' · ');
    if (detail) return `${d.tool.record[state]} · ${detail}`;
  }
  return d.tool[kind][state];
}

const TOOL_TONE: Record<ToolState, string> = {
  pending: 'bg-amber-500/10 border-amber-500/20 text-amber-700 dark:text-amber-300',
  done: 'bg-green-500/10 border-green-500/20 text-green-700 dark:text-green-300',
  failed: 'bg-red-500/10 border-red-500/20 text-red-700 dark:text-red-300',
};

const isTool = (e: RealtimeEvent) => (e.type === 'tool_call' || e.type === 'tool_result') && TOOL_KIND.has(String(e.name));

/** Yang tampil = yang dialami pelanggan: ucapan tamu/agen + langkah tool nyata.
 * Event teknis (metrik, diagnostik, status koneksi) tidak ditampilkan maupun diunduh. */
function visibleEvents(events: RealtimeEvent[]): RealtimeEvent[] {
  return events.filter((e, i) => {
    if (e.type === 'stt' || e.type === 'agent' || e.type === 'filler') return true;
    if (!isTool(e)) return false;
    // tool_call hanya dikirim berstatus pending; begitu hasilnya datang, pil
    // "sedang diproses" disembunyikan agar tidak berdenyut selamanya.
    // ponytail: scan O(n²), events dibatasi 120 (lib/caption.ts CAP).
    return e.type === 'tool_result' || !events.slice(i + 1).some((r) => r.type === 'tool_result' && r.name === e.name);
  });
}

export function TranscriptTimeline({ events }: { events: RealtimeEvent[] }) {
  const { t } = useT();
  const d = t.ops.transcript;
  const shown = visibleEvents(events);
  const viewportRef = useRef<HTMLDivElement>(null);
  const [isAtBottom, setIsAtBottom] = useState(true);
  const [hasNew, setHasNew] = useState(0);

  const handleScroll = () => {
    const el = viewportRef.current;
    if (!el) return;
    const { scrollTop, scrollHeight, clientHeight } = el;
    const atBottom = scrollTop + clientHeight >= scrollHeight - 80;
    setIsAtBottom(atBottom);
    if (atBottom) setHasNew(0);
  };

  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    el.addEventListener('scroll', handleScroll);
    return () => el.removeEventListener('scroll', handleScroll);
  }, []);

  useEffect(() => {
    if (isAtBottom) {
      viewportRef.current?.scrollTo({ top: viewportRef.current.scrollHeight, behavior: 'smooth' });
      setHasNew(0);
    } else {
      setHasNew((n) => n + 1);
    }
  }, [shown.length, isAtBottom]);

  const jumpLatest = () => {
    viewportRef.current?.scrollTo({ top: viewportRef.current.scrollHeight, behavior: 'smooth' });
    setIsAtBottom(true);
    setHasNew(0);
  };

  // Salin dan Unduh = isi yang sama dengan yang terlihat.
  const asText = () =>
    shown
      .map((e) => {
        const ts = formatTsForFile(e.ts);
        if (e.type === 'stt') return `${ts} ${d.roles.guest}: ${e.text ?? ''}`;
        if (e.type === 'agent' || e.type === 'filler') return `${ts} ${d.roles.agent}: ${e.text ?? ''}`;
        return `${ts} ${toolLabel(e, d)}`;
      })
      .join('\n');

  const copy = async () => {
    await navigator.clipboard.writeText(asText());
    toast.success(d.copied);
  };

  const download = () => {
    const blob = new Blob([asText()], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `transcript-${new Date().toISOString().slice(0, 10)}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Card className="flex flex-col h-full">
      <div className="flex items-center justify-between px-4 py-3 border-b">
        <h3 className="text-sm font-medium flex items-center gap-2">
          {d.header.title}
          <Badge variant="outline" className="font-mono text-xs">
            {shown.length}
          </Badge>
        </h3>
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="sm" className="h-7" onClick={copy}>
            <Copy size={12} /> {t.common.actions.copy}
          </Button>
          <Button variant="ghost" size="sm" className="h-7" onClick={download}>
            <Download size={12} /> {d.header.download}
          </Button>
        </div>
      </div>
      <div ref={viewportRef} className="flex-1 overflow-y-auto max-h-[56vh] lg:max-h-[60vh] relative" role="log" aria-live="off">
        {shown.length === 0 ? (
          <div className="p-8 text-center">
            <p className="text-sm text-muted-foreground">{d.empty.title}</p>
            <p className="text-xs text-muted-foreground mt-1">{d.empty.desc}</p>
          </div>
        ) : (
          <div className="p-3 space-y-3">
            {shown.map((e, i) => {
              if (e.type === 'stt') {
                return (
                  <div key={`${e.ts}-${i}`} className="flex justify-start">
                    <div className="max-w-[80%] rounded-2xl rounded-bl-sm bg-secondary px-4 py-2.5 border">
                      <div className="flex items-center gap-2 mb-1">
                        <span className="text-xs font-medium text-muted-foreground">{d.roles.guest}</span>
                        <span className="text-xs text-muted-foreground font-mono">{formatTs(e.ts)}</span>
                      </div>
                      <p className="text-sm leading-relaxed">{e.text as string}</p>
                    </div>
                  </div>
                );
              }
              if (e.type === 'agent') {
                return (
                  <div key={`${e.ts}-${i}`} className="flex justify-end">
                    <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-primary text-primary-foreground px-4 py-2.5">
                      <div className="flex items-center gap-2 mb-1 opacity-80">
                        <span className="text-xs font-medium">{d.roles.agent}</span>
                        <span className="text-xs font-mono">{formatTs(e.ts)}</span>
                      </div>
                      <p className="text-sm leading-relaxed">{e.text as string}</p>
                    </div>
                  </div>
                );
              }
              if (e.type === 'filler') {
                return (
                  <div key={`${e.turn_id || e.ts}-${i}`} className="flex justify-center">
                    <span className="text-xs text-muted-foreground bg-muted rounded-full px-3 py-1 border border-dashed">{(e.text as string) || '...'}</span>
                  </div>
                );
              }
              const state = toolState(e);
              return (
                <div key={`${e.turn_id || e.ts}-${i}`} className="flex justify-center">
                  <span className={cn('flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium', TOOL_TONE[state])}>
                    {toolLabel(e, d)}
                    {state === 'pending' && <span aria-hidden className="size-1.5 rounded-full bg-current animate-pulse" />}
                  </span>
                </div>
              );
            })}
          </div>
        )}
        {hasNew > 0 && !isAtBottom && (
          <div className="sticky bottom-2 flex justify-center pointer-events-none">
            <Button size="sm" className="pointer-events-auto border border-border shadow-sm" onClick={jumpLatest}>
              <ArrowDown size={12} /> {d.newCount.replace('{n}', String(hasNew))}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}
