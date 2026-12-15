'use client';

import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { apiFetch } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import { getSupabase } from '@/lib/supabase';

const endpoint = '/api/integrations/automation-webhook';

export function WebhookSettings({ embedded = false }: { embedded?: boolean } = {}) {
  const { locale } = useT();
  const en = locale === 'en';
  const [user, setUser] = useState('');
  const [key, setKey] = useState('');
  const queryClient = useQueryClient();
  useEffect(() => {
    let active = true;
    let changed = false;
    const auth = getSupabase().auth;
    void auth.getSession().then(({ data }) => { if (active && !changed) setUser(data.session?.user.id ?? ''); });
    const { data } = auth.onAuthStateChange((event, session) => {
      changed = true;
      setUser(session?.user.id ?? '');
      if (event === 'SIGNED_IN' || event === 'SIGNED_OUT') setKey('');
    });
    return () => { active = false; data.subscription.unsubscribe(); };
  }, []);
  const queryKey = ['automation-webhook-settings', user];
  const settings = useQuery({ queryKey, queryFn: () => apiFetch<{configured: boolean}>(endpoint), enabled: !!user,
    retry: false });
  const save = useMutation({
    mutationFn: () => apiFetch<{configured: boolean}>(endpoint, { method: 'PUT', body: JSON.stringify({ signing_key: key }) }),
    onSuccess: (data) => { queryClient.setQueryData(queryKey, data); setKey(''); },
  });
  const formBody = (
    <>
      {embedded ? (
        <h3 className="text-sm font-semibold">{en ? 'Workflow webhooks' : 'Webhook otomasi'}</h3>
      ) : (
        <h2 className="text-base font-semibold">{en ? 'Workflow webhooks' : 'Webhook otomasi'}</h2>
      )}
      <p className="text-sm text-muted-foreground">{en
        ? 'Signing key for outgoing workflow webhooks (HMAC-SHA256).'
        : 'Kunci penandatanganan webhook otomasi keluar (HMAC-SHA256).'}</p>
      {settings.isError ? (
        <p role="status" className="text-sm">{en ? 'Settings unavailable for this account.' : 'Pengaturan tidak tersedia untuk akun ini.'}</p>
      ) : settings.data && (
        <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); if (!save.isPending) save.mutate(); }}>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <label htmlFor="automation-signing-key" className="sr-only">
              {settings.data.configured ? (en ? 'Replace signing key' : 'Ganti kunci penandatanganan') : (en ? 'Signing key' : 'Kunci penandatanganan')}
            </label>
            <Input id="automation-signing-key" className="min-h-10 flex-1 font-mono text-[13px]" type="password" autoComplete="new-password" minLength={32} maxLength={256}
              required value={key} placeholder={settings.data.configured
                ? (en ? 'Paste a new key to replace the saved one' : 'Tempel kunci baru untuk mengganti yang tersimpan')
                : (en ? 'At least 32 characters' : 'Minimal 32 karakter')}
              onChange={(event) => { setKey(event.target.value); save.reset(); }} />
            <Button type="submit" className="min-h-10 shrink-0" disabled={key.length < 32} loading={save.isPending}>{en ? 'Save key' : 'Simpan kunci'}</Button>
          </div>
          {save.isError && <p role="alert" className="text-sm">{en ? 'Could not save the key.' : 'Kunci belum tersimpan.'}</p>}
          {save.isSuccess && <p role="status" className="text-sm">{en ? 'Signing key saved.' : 'Kunci penandatanganan tersimpan.'}</p>}
        </form>
      )}
    </>
  );

  if (embedded) {
    return <div className="space-y-3">{formBody}</div>;
  }

  return <Card className="space-y-3 p-4">{formBody}</Card>;
}
