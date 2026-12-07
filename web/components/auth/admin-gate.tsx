'use client';
import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { useRole } from '@/lib/use-role';
import { useT } from '@/lib/i18n/use-t';

// Admin punya satu dashboard (/admin) — semua halaman user diarahkan ke sana.
export function AdminGate({ children }: { children: React.ReactNode }) {
  const { t } = useT();
  const router = useRouter();
  const { role, loading } = useRole();

  useEffect(() => {
    if (!loading && role === 'admin') router.replace('/admin');
  }, [loading, role, router]);

  if (loading || role === 'admin') {
    return (
      <div className="flex min-h-screen w-full items-center justify-center bg-background">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-muted-foreground/30 border-t-primary" aria-label={t.common.shell.checkingAccess} />
          <p className="text-sm text-muted-foreground">{t.common.shell.loading}</p>
        </div>
      </div>
    );
  }
  return <>{children}</>;
}
