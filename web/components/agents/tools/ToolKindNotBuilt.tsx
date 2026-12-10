'use client';

import Link from 'next/link';

import { Pane, PaneBody, PaneHeader } from '@/components/layout/prototype-workspace';
import { Badge } from '@/components/ui/badge';
import { useT } from '@/lib/i18n/use-t';

/**
 * An honest state for a tab whose surface this build does not have yet: it says
 * what is missing and links to the place that does own the real thing, instead
 * of rendering a control that does nothing.
 */
export function ToolKindNotBuilt({
  title,
  body,
  href,
  linkLabel,
}: {
  title: string;
  body: string;
  href: string;
  linkLabel: string;
}) {
  const { t } = useT();

  return (
    <Pane label={title} testId="tool-kind-not-built" className="min-h-0">
      <PaneHeader title={title} />
      <PaneBody>
        <div className="max-w-prose space-y-3 p-6">
          <Badge variant="secondary">{t.tools.notBuilt.badge}</Badge>
          <p className="text-sm text-muted-foreground">{body}</p>
          <Link href={href} className="inline-block text-sm font-medium underline underline-offset-4">
            {linkLabel}
          </Link>
        </div>
      </PaneBody>
    </Pane>
  );
}
