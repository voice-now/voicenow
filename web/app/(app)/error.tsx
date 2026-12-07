'use client';

import { useEffect } from 'react';
import Link from 'next/link';
import { AlertTriangle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { useT } from '@/lib/i18n/use-t';

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const { t } = useT();
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="mx-auto max-w-2xl py-12">
      <Card className="border-[hsl(var(--destructive))] shadow-none">
        <CardContent className="p-6">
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
              <Button onClick={() => reset()}>{t.common.state.retry}</Button>
              <Button asChild variant="outline">
                <Link href="/dashboard">{t.common.state.backHome}</Link>
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
