'use client';

import { CircleAlert, Loader2, Save } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';

/**
 * The workspace bar's actions: one Save, and the count that comes from the same
 * mapped server state as the bottom pill. No sentence: the count says the same
 * thing in two characters, and the sentence was noise above a canvas.
 */
export function EditorToolbar({
  saving,
  problems,
  lastSave,
  onSave,
}: {
  saving: boolean;
  problems: number;
  lastSave: 'idle' | 'failed' | 'clean';
  onSave: () => void;
}) {
  const { t } = useT();
  const g = t.graphEditor;

  return (
    <div className="flex items-center gap-2">
      {problems ? (
      <span
        data-testid="graph-problem-count"
        title={lastSave === 'failed' ? g.toolbar.validationFailed : g.toolbar.validationIdle}
        className={
          problems
            ? 'inline-flex items-center gap-1 text-xs font-medium text-destructive'
            : 'inline-flex items-center gap-1 text-xs text-muted-foreground'
        }
      >
        <CircleAlert className="h-3.5 w-3.5" aria-hidden />
        {g.problems.count.replace('{n}', String(problems))}
      </span>
      ) : null}
      <Button type="button" size="sm" onClick={onSave} disabled={saving}>
        {saving ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        ) : (
          <Save className="h-4 w-4" aria-hidden />
        )}
        {saving ? g.saving : g.save}
      </Button>
    </div>
  );
}
