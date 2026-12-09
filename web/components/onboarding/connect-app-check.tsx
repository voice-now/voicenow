'use client';

import { ExternalLink } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ConsoleIllustration } from '@/components/vn/console-state';
import { useT } from '@/lib/i18n/use-t';

/**
 * D3: the first wizard screen asks one thing. "No" opens a four-step checklist
 * with deep links; "Yes" goes straight to the three-value form. The
 * illustration appears here and nowhere else in the wizard.
 */

export function AppCheckScreen({ onAnswer }: { onAnswer: (hasMetaApp: boolean) => void }) {
  const { t } = useT();
  const w = t.onboarding.wizard;
  return (
    <section className="panel panel-pad">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <h2 className="panel-title mt-1 text-balance">{w.intro.title}</h2>
          <p className="mt-2 max-w-prose text-sm leading-relaxed text-muted-foreground">{w.intro.lead}</p>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Button type="button" className="min-h-11" onClick={() => onAnswer(true)}>
              {w.intro.yes}
            </Button>
            <Button type="button" variant="outline" className="min-h-11" onClick={() => onAnswer(false)}>
              {w.intro.no}
            </Button>
          </div>
        </div>
        <ConsoleIllustration kind="connect" className="w-28 self-end sm:self-auto" />
      </div>
    </section>
  );
}

export function MetaChecklist({ onDone }: { onDone: () => void }) {
  const { t } = useT();
  const c = t.onboarding.wizard.checklist;
  return (
    <section className="panel panel-pad">
      <h2 className="panel-title text-balance">{c.title}</h2>
      <p className="mt-2 max-w-prose text-sm leading-relaxed text-muted-foreground">{c.lead}</p>
      <ol className="mt-5 space-y-4">
        {c.items.map((item, index) => (
          <li key={item.title} className="flex gap-3">
            <span aria-hidden className="w-4 shrink-0 text-sm tabular-nums text-muted-foreground">
              {index + 1}
            </span>
            <div className="min-w-0">
              <p className="text-sm font-medium">{item.title}</p>
              <p className="mt-1 text-sm text-muted-foreground">{item.body}</p>
              <a
                href={item.href}
                target="_blank"
                rel="noreferrer"
                className="mt-2 inline-flex min-h-11 items-center gap-1.5 text-sm font-medium text-primary hover:underline"
              >
                {item.action}
                <ExternalLink className="size-4" aria-hidden />
              </a>
            </div>
          </li>
        ))}
      </ol>
      <div className="mt-6">
        <Button type="button" className="min-h-11" onClick={onDone}>
          {c.done}
        </Button>
      </div>
    </section>
  );
}
