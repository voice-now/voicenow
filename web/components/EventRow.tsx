'use client';

import { Badge } from '@/components/ui/badge';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';

export interface LiveEvent {
  type: string;
  source?: string;
  call_id?: string;
  ts?: string;
  text?: string;
  name?: string;
  args?: any;
  result?: any;
  t_e2e?: number;
  action?: string;
  msg?: string;
  [k: string]: any;
}

const toneClass: Record<string, string> = {
  blue: 'bg-blue-900/40 text-blue-300 border-blue-700',
  green: 'bg-green-900/40 text-green-300 border-green-700',
  amber: 'bg-amber-900/40 text-amber-300 border-amber-700',
  red: 'bg-red-900/40 text-red-300 border-red-700',
  slate: 'bg-secondary text-foreground border-slate-600',
  purple: 'bg-purple-900/40 text-purple-300 border-purple-700',
};

export function toneForSource(source: string | undefined): string {
  switch (source) {
    case 'webrtc':
      return 'blue';
    case 'whatsapp':
      return 'green';
    case 'operator':
      return 'amber';
    default:
      return 'slate';
  }
}

export function EventRow({ event }: { event: LiveEvent }) {
  const { t } = useT();
  const fmt = useFmt();
  // Log tetap 24 jam di semua locale — jam 12-jam bikin urutan event susah dibaca.
  const ts = event.ts
    ? fmt.time(event.ts, { hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })
    : '';
  return (
    <div className="flex items-start gap-2 px-3 py-2 rounded bg-muted/50 hover:bg-secondary transition-colors">
      <span className="text-xs text-muted-foreground font-mono tabular-nums">{ts}</span>
      <Badge variant="secondary" className={toneClass.slate}>{event.type}</Badge>
      {event.source && <Badge variant="secondary" className={toneClass[toneForSource(event.source)] || toneClass.slate}>{event.source}</Badge>}
      <div className="flex-1 text-sm">
        {event.type === 'stt' && <span className="text-yellow-300">{event.text}</span>}
        {event.type === 'agent' && <span className="text-blue-300">{event.text}</span>}
        {event.type === 'tool_call' && (
          <span className="text-green-300">
            {event.name}({JSON.stringify(event.args)})
            {event.result && (
              <span className="text-muted-foreground"> → {JSON.stringify(event.result)}</span>
            )}
          </span>
        )}
        {event.type === 'metric' && (
          <span className="text-purple-300">
            t_e2e={event.t_e2e?.toFixed?.(3) ?? '?'}s
          </span>
        )}
        {event.type === 'status' && <span className="text-muted-foreground">{event.msg ?? event.text}</span>}
        {event.type === 'intervention' && (
          <span className="text-amber-300">
            {t.operations.events.operator} {event.action}
            {event.text && <span className="text-muted-foreground"> &ldquo;{event.text}&rdquo;</span>}
          </span>
        )}
      </div>
    </div>
  );
}
