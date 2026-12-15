'use client';

import { ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { apiFetch } from '@/lib/api';
import { useT } from '@/lib/i18n/use-t';
import { getSupabase } from '@/lib/supabase';

type Template = { id: number; name: string; body: string };

/** Templates only populate the reviewed draft; selecting one never sends it. */
export function MessageTemplates({ onUse, managementOnly = false }: { onUse: (text: string) => void; managementOnly?: boolean }) {
  const { locale } = useT();
  const en = locale === 'en';
  const qc = useQueryClient();
  const [editing, setEditing] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [body, setBody] = useState('');
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null);
  const [identity, setIdentity] = useState<{ id: string; token: string } | null>(null);
  const owner = useRef<string | null>(null);
  useEffect(() => {
    let active = true;
    let changes = 0;
    const auth = getSupabase().auth;
    const applySession = (session: { user?: { id?: string }; access_token?: string } | null) => {
      if (!active) return;
      const nextOwner = session?.user?.id || null;
      if (nextOwner !== owner.current) {
        owner.current = nextOwner;
        setEditing(null); setName(''); setBody(''); setConfirmDelete(null);
      }
      setIdentity(nextOwner && session?.access_token ? { id: nextOwner, token: session.access_token } : null);
    };
    const { data } = auth.onAuthStateChange((_event, session) => { changes += 1; applySession(session); });
    void auth.getSession().then(({ data: initial }) => { if (changes === 0) applySession(initial.session); }).catch(() => { if (changes === 0) applySession(null); });
    return () => { active = false; data.subscription.unsubscribe(); };
  }, []);
  const key = ['message-templates', identity?.id];
  const headers: Record<string, string> = identity ? { Authorization: `Bearer ${identity.token}` } : {};
  const templates = useQuery({ queryKey: key, enabled: !!identity, queryFn: () => apiFetch<Template[]>('/api/message-templates', { headers }) });
  const save = useMutation({
    mutationFn: () => apiFetch<Template>(editing === null ? '/api/message-templates' : `/api/message-templates/${editing}`, {
      method: editing === null ? 'POST' : 'PUT', headers, body: JSON.stringify({ name, body }),
    }),
    onSuccess: () => {
      if (owner.current !== identity?.id) return;
      setName(''); setBody(''); setEditing(null);
      void qc.invalidateQueries({ queryKey: key });
      toast.success(en ? 'Template saved' : 'Template disimpan');
    },
    onError: () => toast.error(en ? 'Could not save template. Please try again.' : 'Template tidak tersimpan. Coba lagi.'),
  });
  const remove = useMutation({
    mutationFn: (id: number) => apiFetch<void>(`/api/message-templates/${id}`, { method: 'DELETE', headers }),
    onSuccess: () => {
      if (owner.current !== identity?.id) return;
      setConfirmDelete(null); void qc.invalidateQueries({ queryKey: key });
      toast.success(en ? 'Template deleted' : 'Template dihapus');
    },
    onError: () => toast.error(en ? 'Could not delete template. Please try again.' : 'Template tidak terhapus. Coba lagi.'),
  });
  const busy = save.isPending || remove.isPending || !identity;
  return (
    <div className="space-y-3">
    {!managementOnly && templates.data && templates.data.length > 0 && (
      <div className="space-y-2" data-testid="custom-quick-actions">
        <p className="text-xs font-medium">{en ? 'Your quick actions' : 'Aksi cepat Anda'}</p>
        <div className="flex flex-wrap gap-2">
          {templates.data.map((item) => <Button key={item.id} size="sm" variant="outline" className="focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2" onClick={() => onUse(item.body)}>{item.name}</Button>)}
        </div>
      </div>
    )}
    <details className="group rounded-lg border border-border" data-testid="message-templates">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3.5 py-2.5 text-sm font-medium">
        {en ? 'Message templates' : 'Template pesan'}
        <span className="flex items-center gap-2 text-xs font-normal text-muted-foreground">
          {templates.data ? `${templates.data.length}` : ''}
          <ChevronDown size={14} aria-hidden className="transition-transform group-open:rotate-180 motion-reduce:transition-none" />
        </span>
      </summary>
      <div className="border-t border-border p-3.5">
      {templates.isPending ? <p className="mt-2 text-xs">{en ? 'Loading templates…' : 'Memuat template…'}</p> : templates.isError ? (
        <div className="mt-2 text-xs text-destructive" role="alert">
          {en ? 'Templates could not be loaded.' : 'Template tidak dapat dimuat.'}{' '}
          <button className="underline" onClick={() => templates.refetch()}>{en ? 'Retry' : 'Coba lagi'}</button>
        </div>
      ) : templates.data.length === 0 ? <p className="mt-2 text-xs text-muted-foreground">{en ? 'No templates yet.' : 'Belum ada template.'}</p> : (
        <ul className="space-y-2">
          {templates.data.map((item) => <li key={item.id} className="rounded-md border border-border p-2.5 text-xs">
            <p className="font-medium break-words">{item.name}</p>
            <p className="mt-1 whitespace-pre-wrap break-words text-muted-foreground">{item.body}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {!managementOnly && <Button size="sm" variant="outline" onClick={() => onUse(item.body)}>{en ? 'Use in draft' : 'Gunakan di draf'}</Button>}
              <Button size="sm" variant="outline" onClick={() => { setEditing(item.id); setName(item.name); setBody(item.body); setConfirmDelete(null); }}>{en ? 'Edit' : 'Edit'}</Button>
              {confirmDelete === item.id ? <>
                <Button size="sm" variant="destructive" disabled={busy} onClick={() => remove.mutate(item.id)}>{en ? 'Confirm delete' : 'Ya, hapus'}</Button>
                <Button size="sm" variant="outline" onClick={() => setConfirmDelete(null)}>{en ? 'Cancel' : 'Batal'}</Button>
              </> : <Button size="sm" variant="outline" onClick={() => setConfirmDelete(item.id)}>{en ? 'Delete' : 'Hapus'}</Button>}
            </div>
          </li>)}
        </ul>
      )}
      <form className="mt-3 space-y-2 border-t border-border pt-3" onSubmit={(event) => { event.preventDefault(); if (!busy) save.mutate(); }}>
        <p className="text-xs font-medium">{editing === null ? (en ? 'New template' : 'Template baru') : (en ? 'Edit template' : 'Edit template')}</p>
        <label className="block text-xs text-muted-foreground" htmlFor="template-name">{en ? 'Name' : 'Nama'}</label>
        <Input id="template-name" className="min-h-9" value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required />
        <label className="block text-xs text-muted-foreground" htmlFor="template-body">{en ? 'Message' : 'Isi pesan'}</label>
        <Textarea id="template-body" className="min-h-[72px]" value={body} onChange={(event) => setBody(event.target.value)} maxLength={1000} required rows={3} />
        <div className="flex gap-2">
          <Button type="submit" size="sm" disabled={busy || !name.trim() || !body.trim()}>{save.isPending ? (en ? 'Saving…' : 'Menyimpan…') : (en ? 'Save template' : 'Simpan template')}</Button>
          {editing !== null && <Button size="sm" variant="outline" onClick={() => { setEditing(null); setName(''); setBody(''); }}>{en ? 'Cancel' : 'Batal'}</Button>}
        </div>
      </form>
      </div>
    </details>
    </div>
  );
}
