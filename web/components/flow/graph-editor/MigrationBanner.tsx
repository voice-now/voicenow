'use client';

import { useState } from 'react';
import { ArrowRight, TriangleAlert } from 'lucide-react';

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import type { HumanDecision } from '@/lib/flow/graph-types';
import { useT } from '@/lib/i18n/use-t';

/**
 * Shown while the tenant still runs the old step list. It lists what the
 * converter could not decide on its own and applies the migration only after
 * an explicit confirmation; the write itself is the server's call.
 */
export function MigrationBanner({
  decisions,
  warnings,
  applying,
  onApply,
}: {
  decisions: HumanDecision[];
  warnings: string[];
  applying: boolean;
  onApply: () => void;
}) {
  const { t } = useT();
  const g = t.graphEditor.migration;
  const [open, setOpen] = useState(false);
  return (
    <Alert data-testid="graph-migration-banner">
      <TriangleAlert className="h-4 w-4" aria-hidden />
      <AlertTitle>{g.title}</AlertTitle>
      <AlertDescription>
        <p className="text-sm leading-relaxed">{g.body}</p>
        {decisions.length ? (
          <div className="mt-2 space-y-1">
            <p className="text-xs font-medium">{g.decisions}</p>
            <ul className="list-disc space-y-1 pl-4 text-xs">
              {decisions.map((item, index) => (
                <li key={index}>
                  <span className="font-medium">{item.where}</span> — {item.decision}{' '}
                  <span className="text-muted-foreground">({item.reason})</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {warnings.length ? (
          <ul className="mt-2 list-disc space-y-1 pl-4 text-xs text-destructive">
            {warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        ) : null}
        <Button
          type="button"
          size="sm"
          className="mt-3"
          disabled={applying}
          onClick={() => setOpen(true)}
        >
          {applying ? g.applying : g.apply}
          <ArrowRight className="h-4 w-4" aria-hidden />
        </Button>
      </AlertDescription>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{g.confirmTitle}</DialogTitle>
            <DialogDescription>{g.confirmBody}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
              {g.cancel}
            </Button>
            <Button
              type="button"
              disabled={applying}
              onClick={() => {
                setOpen(false);
                onApply();
              }}
            >
              {applying ? g.applying : g.confirm}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Alert>
  );
}
