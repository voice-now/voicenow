'use client';

import { Button, Card } from 'antd';
import { SearchX } from 'lucide-react';
import { useT } from '@/lib/i18n/use-t';


export default function NotFound() {
  const { t } = useT();
  return (
    <div className="mx-auto max-w-lg py-16 text-center">
      <Card className="shadow-none" styles={{ body: { padding: '48px 24px' } }}>
        <div className="flex flex-col items-center">
          <span className="mb-4 grid h-14 w-14 place-items-center rounded-full bg-[hsl(var(--secondary))] text-[hsl(var(--muted-foreground))]">
            <SearchX size={24} aria-hidden />
          </span>
          <h1 className="text-xl font-semibold">{t.common.state.notFound}</h1>
          <p className="mt-2 max-w-sm text-sm text-[hsl(var(--muted-foreground))]">{t.common.state.notFoundDesc}</p>
          <Button type="primary" className="mt-6 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" href="/dashboard">
            {t.common.state.backHome}
          </Button>
        </div>
      </Card>
    </div>
  );
}
