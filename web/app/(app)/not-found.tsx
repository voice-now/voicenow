'use client';

import Link from 'next/link';
import { SearchX } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { useT } from '@/lib/i18n/use-t';

export default function NotFound() {
  const { t } = useT();
  return (
    <div className="mx-auto max-w-lg py-16 text-center">
      <Card className="shadow-none">
        <CardContent className="flex flex-col items-center p-10">
          <span className="mb-4 grid h-14 w-14 place-items-center rounded-full bg-[hsl(var(--secondary))] text-[hsl(var(--muted-foreground))]">
            <SearchX size={24} aria-hidden />
          </span>
          <h1 className="text-xl font-semibold">{t.common.state.notFound}</h1>
          <p className="mt-2 max-w-sm text-sm text-[hsl(var(--muted-foreground))]">{t.common.state.notFoundDesc}</p>
          <Button asChild className="mt-6">
            <Link href="/dashboard">{t.common.state.backHome}</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
