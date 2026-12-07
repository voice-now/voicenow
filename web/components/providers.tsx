'use client';

import * as React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { SidebarProvider } from '@/components/ui/sidebar';
import { Toaster } from '@/components/ui/sonner';
import { TooltipProvider } from '@/components/ui/tooltip';
import { getSupabase } from '@/lib/supabase';

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 8_000,
        gcTime: 60_000,
        retry: 1,
        refetchOnWindowFocus: false,
      },
      mutations: {
        retry: 0,
      },
    },
  });
}

export function AccountQueryScope({ children }: { children: React.ReactNode }) {
  const [scope, setScope] = React.useState<{ userId: string | null; client: QueryClient } | null>(null);
  const current = React.useRef<{ userId: string | null; client: QueryClient } | null>(null);
  const [sessionError, setSessionError] = React.useState(false);
  React.useEffect(() => {
    let active = true;
    let changes = 0;
    const apply = (session: { user?: { id?: string }; access_token?: string } | null) => {
      if (!active) return;
      const userId = session?.user?.id || null;
      if (session && (!userId || !session.access_token)) {
        if (current.current) {
          void current.current.client.cancelQueries();
          current.current.client.clear();
          current.current = null;
        }
        setScope(null);
        setSessionError(true);
        return;
      }
      setSessionError(false);
      if (current.current?.userId === userId) return;
      if (current.current) {
        void current.current.client.cancelQueries();
        current.current.client.clear();
      }
      const next = { userId, client: makeQueryClient() };
      current.current = next;
      setScope(next);
    };
    try {
      const auth = getSupabase().auth;
      const { data } = auth.onAuthStateChange((_event, session) => { changes += 1; apply(session); });
      void auth.getSession().then(({ data: result, error }) => {
        if (!active || changes !== 0) return;
        if (error) { setSessionError(true); return; }
        apply(result.session);
      }).catch(() => { if (active && changes === 0) setSessionError(true); });
      return () => { active = false; data.subscription.unsubscribe(); };
    } catch {
      void Promise.resolve().then(() => { if (active) setSessionError(true); });
      return () => { active = false; };
    }
  }, []);

  if (!scope) return <div role={sessionError ? 'alert' : 'status'} className="flex min-h-screen items-center justify-center p-6 text-sm text-muted-foreground">{sessionError ? 'Sesi tidak dapat diperiksa. Muat ulang halaman untuk mencoba lagi.' : 'Memeriksa sesi…'}</div>;
  return (
    <QueryClientProvider key={scope.userId ?? 'anonymous'} client={scope.client}>
      {children}
    </QueryClientProvider>
  );
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = React.useState(makeQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={200}>
        <SidebarProvider>{children}</SidebarProvider>
        <Toaster richColors position="top-right" />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
