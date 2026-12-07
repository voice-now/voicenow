'use client';

import { useEffect, useState } from 'react';
import { getSupabase } from '@/lib/supabase';

// ponytail: per-session in-module cache (one query per session), add TTL/invalidation if role can change mid-session
let cachedRole: string | null | undefined;
let cachedUserId: string | null = null;

export function useRole(): { role: string | null; loading: boolean } {
  const [role, setRole] = useState<string | null>(() =>
    cachedRole !== undefined ? (cachedRole as string | null) : null,
  );
  const [loading, setLoading] = useState(() => cachedRole === undefined);

  useEffect(() => {
    let cancelled = false;

    async function fetchRole() {
      const { data: sessionData } = await getSupabase().auth.getSession();
      if (cancelled) return;
      const user = sessionData.session?.user;
      if (!user) {
        cachedRole = null;
        cachedUserId = null;
        setRole(null);
        setLoading(false);
        return;
      }
      if (cachedUserId === user.id && cachedRole !== undefined) {
        setRole(cachedRole as string | null);
        setLoading(false);
        return;
      }
      const { data, error } = await getSupabase()
        .from('profiles')
        .select('role')
        .eq('id', user.id)
        .single();
      if (cancelled) return;
      if (error || !data) {
        cachedRole = null;
        cachedUserId = user.id;
        setRole(null);
      } else {
        cachedRole = (data as { role: string }).role ?? null;
        cachedUserId = user.id;
        setRole(cachedRole as string | null);
      }
      setLoading(false);
    }

    fetchRole();

    const { data: sub } = getSupabase().auth.onAuthStateChange((event) => {
      if (event === 'SIGNED_OUT') {
        cachedRole = null;
        cachedUserId = null;
        setRole(null);
        setLoading(false);
      }
      if (event === 'SIGNED_IN') {
        // Invalidate cache so next mount re-fetches; if already mounted, re-fetch now
        if (cachedUserId !== null) {
          cachedRole = undefined;
          cachedUserId = null;
        }
        fetchRole();
      }
    });

    return () => {
      cancelled = true;
      sub.subscription.unsubscribe();
    };
  }, []);

  return { role, loading };
}
