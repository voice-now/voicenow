'use client';

import { useEffect } from 'react';
import { Button, Card } from 'antd';
import { AlertTriangle } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';


export default function Error({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const { t } = useT();
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="mx-auto max-w-2xl py-12">
      <Card
        className="shadow-none"
        styles={{ body: { padding: 24 } }}
        style={{ borderColor: 'hsl(var(--destructive))' }}
      >
        <div className="flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-full bg-[hsl(var(--destructive))]/15 text-[hsl(var(--destructive))]">
            <AlertTriangle size={20} aria-hidden />
          </span>
          <div>
            <h2 className="text-base font-semibold">{t.common.state.errorTitle}</h2>
            <p className="text-sm text-[hsl(var(--muted-foreground))]">{t.common.state.errorDesc}</p>
          </div>
        </div>

        <div className="mt-4 space-y-4">
          {/* LF-037: never show raw exception text to customers; a reference code is enough
              for support (the full error stays in the browser console). */}
          {error.digest && (
            <p className="text-xs text-[hsl(var(--muted-foreground))]">
              Ref: <span className="font-mono">{error.digest}</span>
            </p>
          )}
          <div className="flex gap-2">
            <Button type="primary" className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" onClick={() => reset()}>
              {t.common.state.retry}
            </Button>
            <Button className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" href="/dashboard">
              {t.common.state.backHome}
            </Button>
          </div>
        </div>
      </Card>
    </div>
  );
}
