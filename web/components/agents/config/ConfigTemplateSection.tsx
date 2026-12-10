'use client';

import Link from 'next/link';

import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';

const SELECT_CLS =
  'flex h-9 w-full items-center rounded-[var(--radius-sm)] border border-[hsl(var(--border))] bg-[hsl(var(--surface))] px-2.5 text-[13px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[hsl(var(--ring))] sm:w-52';

const TEMPLATE_IDS = ['receptionist', 'support', 'sales', 'blank'] as const;

/**
 * The flow template belongs to neither column: it replaces the flow, it does not
 * describe this agent. It stays behind a disclosure below both columns, with
 * every field and API call the old single-column page had.
 */
export function ConfigTemplateSection({
  businessVerticalLabel,
  templateId,
  onTemplateId,
  onApply,
  applyNotes,
}: {
  businessVerticalLabel: string;
  templateId: string;
  onTemplateId: (value: string) => void;
  onApply: () => void;
  applyNotes: string[];
}) {
  const { t } = useT();
  const c = t.agentConfig;

  return (
    <details className="panel panel-pad">
      <summary className="cursor-pointer text-[13px] font-medium text-muted-foreground hover:text-foreground">
        {c.template.title}
      </summary>
      <div className="mt-3 space-y-3">
        <div className="set-row">
          <div>
            <p className="set-row__label">{c.template.businessTypeLabel}</p>
            <p className="set-row__desc">{businessVerticalLabel}</p>
          </div>
          <Link href="/settings" className="btn btn--sm">
            {c.template.changeBusinessType}
          </Link>
        </div>

        <div className="well space-y-2">
          <p className="text-[13px] font-medium">{c.template.applyTitle}</p>
          <p className="text-xs text-muted-foreground">{c.template.applyBody}</p>
          <div className="flex flex-wrap items-center gap-2">
            <select
              data-testid="apply-template-select"
              className={SELECT_CLS}
              value={templateId}
              onChange={(event) => onTemplateId(event.target.value)}
              aria-label={c.template.applyTitle}
            >
              {TEMPLATE_IDS.map((id) => (
                <option key={id} value={id}>
                  {t.common.agentTemplate[id]}
                </option>
              ))}
            </select>
            <Button size="sm" onClick={onApply}>
              {c.template.applyCta}
            </Button>
          </div>
          {applyNotes.length > 0 ? (
            <div role="status" className="space-y-1 pt-2 text-xs">
              <ul className="list-disc pl-5">
                {applyNotes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
              <Link className="font-medium underline" href="/automations">
                {t.dashboard.automationReview.cta}
              </Link>
            </div>
          ) : null}
        </div>
      </div>
    </details>
  );
}
