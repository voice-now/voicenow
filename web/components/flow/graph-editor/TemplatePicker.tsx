'use client';

import { LayoutTemplate } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { useT } from '@/lib/i18n/use-t';

import { TEMPLATE_IDS, type TemplateId } from './templates';

/**
 * The empty state's honest starting point: four small graphs, the same names
 * as the step-list catalogue. Picking one only fills the editor; it is written
 * when the tenant saves, so an accidental click costs nothing.
 */
export function TemplatePicker({ onPick }: { onPick: (id: TemplateId) => void }) {
  const { t } = useT();
  const g = t.graphEditor.templates;
  return (
    <section className="space-y-3" aria-labelledby="graph-templates-title" data-testid="graph-templates">
      <div>
        <h3 id="graph-templates-title" className="flex items-center gap-2 text-sm font-semibold">
          <LayoutTemplate className="h-4 w-4" aria-hidden />
          {g.title}
        </h3>
        <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{g.body}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {TEMPLATE_IDS.map((id) => (
          <Card key={id} className="flex flex-col">
            <CardHeader className="p-4 pb-2">
              <CardTitle className="text-sm">{g.names[id]}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-1 flex-col gap-3 p-4 pt-0">
              <p className="flex-1 text-xs leading-relaxed text-muted-foreground">
                {g.descriptions[id]}
              </p>
              <Button type="button" variant="outline" size="sm" onClick={() => onPick(id)}>
                {g.use}
              </Button>
            </CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}
