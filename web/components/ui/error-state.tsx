'use client';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { AlertTriangle } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = useT();
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertTitle>{t.common.state.errorTitle}</AlertTitle>
      <AlertDescription className="flex items-center justify-between gap-4">
        <span className="text-sm">{message}</span>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry} className="min-h-11 shrink-0">
            {t.common.state.retry}
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}
