'use client';

import { CircleAlert, CircleCheck, Loader2, Save } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';

/**
 * The slim bar above the node list: the one Save, the count that comes from
 * the same mapped server state as the bottom pill, and one honest sentence
 * about what the server last said. It never claims a validation ran client
 * side.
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
  const line =
    lastSave === 'failed'
      ? g.toolbar.validationFailed
      : lastSave === 'clean'
        ? g.toolbar.validationClean
        : g.toolbar.validationIdle;

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-[var(--radius-card)] border border-[hsl(var(--border))] bg-[hsl(var(--card))] px-3 py-2">
      <Button type="button" size="sm" onClick={onSave} disabled={saving}>
        {saving ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        ) : (
          <Save className="h-4 w-4" aria-hidden />
        )}
        {saving ? g.saving : g.save}
      </Button>
      <Badge
        variant={problems ? 'destructive' : 'outline'}
        className="gap-1"
        data-testid="graph-problem-count"
      >
        {problems ? (
          <CircleAlert className="h-3 w-3" aria-hidden />
        ) : (
          <CircleCheck className="h-3 w-3" aria-hidden />
        )}
        {problems ? g.problems.count.replace('{n}', String(problems)) : g.problems.none}
      </Badge>
      <p className="ml-auto text-xs leading-snug text-muted-foreground" data-testid="graph-validation-line">
        {line}
      </p>
    </div>
  );
}
