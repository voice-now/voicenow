'use client';

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';

/**
 * The two dialogs the page opens: applying a template (a destructive replace,
 * so it is confirmed) and the rendered instructions the agent will read.
 */
export function ConfigDialogs({
  applyOpen,
  templateLabel,
  applyError,
  applying,
  onCancelApply,
  onConfirmApply,
  instructionsOpen,
  instructionsText,
  onInstructionsOpenChange,
}: {
  applyOpen: boolean;
  templateLabel: string;
  applyError: string;
  applying: boolean;
  onCancelApply: () => void;
  onConfirmApply: () => void;
  instructionsOpen: boolean;
  instructionsText: string;
  onInstructionsOpenChange: (open: boolean) => void;
}) {
  const { t } = useT();
  const c = t.agentConfig;

  return (
    <>
      <Dialog
        open={applyOpen}
        onOpenChange={(open) => {
          if (open || applying) return;
          onCancelApply();
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{c.template.applyConfirmTitle}</DialogTitle>
            <DialogDescription className="sr-only">{c.template.applyConfirmBody}</DialogDescription>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">{c.template.applyConfirmBody}</p>
          <p className="mt-2 text-sm font-medium">{templateLabel}</p>
          {applyError ? (
            <p role="alert" className="mt-3 text-sm text-destructive">
              {applyError}
            </p>
          ) : null}
          <DialogFooter className="gap-2">
            <Button variant="outline" className="min-h-11" disabled={applying} onClick={onCancelApply}>
              {c.template.applyConfirmCancel}
            </Button>
            <Button variant="destructive" className="min-h-11" loading={applying} onClick={onConfirmApply}>
              {c.template.applyConfirmOk}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={instructionsOpen} onOpenChange={onInstructionsOpenChange}>
        <DialogContent className="sm:max-w-[720px]">
          <DialogHeader>
            <DialogTitle>{c.footer.instructionsTitle}</DialogTitle>
            <DialogDescription className="sr-only">{c.footer.instructionsTitle}</DialogDescription>
          </DialogHeader>
          <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded-lg border border-[hsl(var(--border))] bg-[hsl(var(--muted))] p-3 text-[12px] leading-relaxed">
            {instructionsText}
          </pre>
        </DialogContent>
      </Dialog>
    </>
  );
}
