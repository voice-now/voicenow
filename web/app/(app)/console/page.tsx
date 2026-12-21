'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { MessageSquare, RefreshCw, ShieldCheck, UserRound } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { ApiError, apiFetch } from '@/lib/api';
import { getApiBase } from '@/lib/env';
import { webchatSendFeedback } from '@/lib/webchat-console';

type SiteInfo = {
  site_key: string;
  display_name: string;
  greeting: string;
  allowed_origins: string[];
  max_message_chars: number;
  embed_snippet: string;
  demo_path: string;
};

type Thread = {
  conversation_id: string;
  mode: 'ai' | 'human';
  generation: number;
  handoff: { reason: string; created_at?: string | null } | null;
  last_message?: string | null;
  last_message_at?: string | null;
  last_sender?: string | null;
};

type ThreadList = { items: Thread[]; complete: boolean };

type InboxMessage = {
  message_id: string;
  content: string;
  created_at: string;
  direction: 'incoming' | 'outgoing';
  sender?: 'customer' | 'ai' | 'human' | 'system' | string;
  dispatch_status?: string | null;
  provider_error?: string | null;
};

type MessageList = { items: InboxMessage[]; complete: boolean };

type LiveMessage = { id: string; text: string; sender: string; status: string };

function newSessionId(): string {
  const cryptoApi = typeof window !== 'undefined' ? window.crypto : undefined;
  if (cryptoApi && typeof cryptoApi.randomUUID === 'function') {
    return cryptoApi.randomUUID().replace(/-/g, '');
  }
  const bytes = new Uint8Array(16);
  if (cryptoApi && cryptoApi.getRandomValues) cryptoApi.getRandomValues(bytes);
  else for (let index = 0; index < bytes.length; index += 1) bytes[index] = Math.floor(Math.random() * 256);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
}

function newMessageId(): string {
  return `${newSessionId()}-${Date.now().toString(36)}`;
}

function timeOf(value: string | null | undefined): string {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
}

const senderLabel: Record<string, string> = {
  customer: 'customer',
  ai: 'ai',
  human: 'human',
  staff: 'human',
  system: 'system',
};

/** Inbox verification: only web chat threads show up here. */
function mergeConversation(threads: ThreadList | undefined, conversation: string): Thread | undefined {
  return threads?.items.find((row) => row.conversation_id === conversation);
}

export default function WebchatConsolePage() {
  const queryClient = useQueryClient();
  const [sessionId, setSessionId] = useState('');
  const [siteKey, setSiteKey] = useState('');
  const [live, setLive] = useState<LiveMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [staffDraft, setStaffDraft] = useState('');
  const [streamState, setStreamState] = useState<'starting' | 'connected' | 'reconnecting' | 'offline'>('starting');
  const [notice, setNotice] = useState('');
  const logRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const stored = window.localStorage.getItem('vn-webchat-console-session');
    const value = stored && /^[A-Za-z0-9_-]{16,64}$/.test(stored) ? stored : newSessionId();
    window.localStorage.setItem('vn-webchat-console-session', value);
    setSessionId(value);
  }, []);

  const site = useQuery({
    queryKey: ['webchat-site'],
    queryFn: () => apiFetch<SiteInfo>('/api/webchat/site'),
    retry: false,
  });

  useEffect(() => {
    if (site.data?.site_key) setSiteKey(site.data.site_key);
  }, [site.data?.site_key]);

  const conversation = siteKey && sessionId ? `${siteKey}:${sessionId}` : '';

  const threads = useQuery({
    queryKey: ['webchat-threads', siteKey],
    queryFn: () => apiFetch<ThreadList>('/api/inbox/conversations', { params: { channel: 'webchat' } }),
    enabled: !!siteKey,
    refetchInterval: 4000,
    retry: false,
  });

  const messages = useQuery({
    queryKey: ['webchat-messages', conversation],
    queryFn: () =>
      apiFetch<MessageList>('/api/inbox/messages', { params: { conversation_id: conversation, channel: 'webchat' } }),
    enabled: !!conversation,
    refetchInterval: 3000,
    retry: false,
  });

  const thread = useMemo(() => mergeConversation(threads.data, conversation), [threads.data, conversation]);

  useEffect(() => {
    if (!siteKey || !sessionId) return;
    const params = new URLSearchParams({ site_key: siteKey, session_id: sessionId });
    const source = new EventSource(`${getApiBase()}/api/webchat/stream?${params.toString()}`);
    setStreamState('starting');
    source.addEventListener('open', () => setStreamState('connected'));
    source.addEventListener('error', () => setStreamState('reconnecting'));
    source.addEventListener('message', (event) => {
      try {
        const payload = JSON.parse(event.data) as { text?: string; sender?: string; status?: string };
        if (!payload.text) return;
        setLive((rows) => {
          const id = `${event.lastEventId}:${payload.text}`;
          if (rows.some((row) => row.id === id)) return rows;
          return [...rows, { id, text: payload.text as string, sender: payload.sender || 'ai', status: payload.status || 'sent' }];
        });
      } catch {
        /* a malformed event is ignored; the stream reconnects on its own */
      }
    });
    return () => source.close();
  }, [siteKey, sessionId]);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [live.length, messages.data?.items.length]);

  const send = useMutation({
    mutationFn: async (text: string) => {
      if (!siteKey || !sessionId) throw new Error('The site is still loading.');
      return apiFetch<{
        ok: boolean;
        duplicate: boolean;
        ai_replied: boolean;
        handoff: boolean;
        retryable?: boolean;
      }>(
        '/api/webchat/message',
        {
          method: 'POST',
          body: JSON.stringify({
            site_key: siteKey,
            session_id: sessionId,
            message_id: newMessageId(),
            text,
          }),
        },
      );
    },
    onSuccess: (data, text) => {
      setLive((rows) => [...rows, { id: `visitor:${newMessageId()}`, text, sender: 'customer', status: 'received' }]);
      // A retryable failure or a thread already in human mode still returns ok;
      // keep the draft and name the explicit "Return to AI" step instead of
      // silently leaving the visitor without an answer.
      const feedback = webchatSendFeedback(data, thread?.mode ?? null);
      setDraft(feedback.keepDraft ? text : '');
      setNotice(feedback.notice);
      void queryClient.invalidateQueries({ queryKey: ['webchat-threads'] });
      void queryClient.invalidateQueries({ queryKey: ['webchat-messages', conversation] });
      void messages.refetch();
      void threads.refetch();
    },
    onError: (error) => {
      setNotice(
        error instanceof ApiError && error.status === 429
          ? 'The message limit for this session was reached. Wait a minute and try again.'
          : 'The message could not be sent. Check the API and try again.',
      );
    },
  });

  const changeMode = useMutation({
    mutationFn: async (mode: 'ai' | 'human') => {
      if (!thread) throw new Error('No thread yet. Send a visitor message first.');
      return apiFetch<{ mode: string }>('/api/inbox/mode', {
        method: 'POST',
        body: JSON.stringify({
          conversation_id: conversation,
          mode,
          expected_generation: thread.generation,
          channel: 'webchat',
        }),
      });
    },
    onSuccess: () => {
      setNotice('');
      void queryClient.invalidateQueries({ queryKey: ['webchat-threads'] });
    },
    onError: () => setNotice('The handoff state changed. Refresh the inbox and try again.'),
  });

  const staffReply = useMutation({
    mutationFn: async (text: string) =>
      apiFetch<{ ok: boolean; status: string }>('/api/inbox/reply', {
        method: 'POST',
        body: JSON.stringify({
          conversation_id: conversation,
          text,
          channel: 'webchat',
          idempotency_key: `console-${newMessageId()}`,
        }),
      }),
    onSuccess: () => {
      setStaffDraft('');
      setNotice('');
      void queryClient.invalidateQueries({ queryKey: ['webchat-messages', conversation] });
    },
    onError: () => setNotice('The staff reply could not be delivered.'),
  });

  function resetConversation() {
    const value = newSessionId();
    window.localStorage.setItem('vn-webchat-console-session', value);
    setSessionId(value);
    setLive([]);
    setDraft('');
    setStaffDraft('');
    setNotice('');
  }

  const threadRows = threads.data?.items ?? [];
  const inboxRows = [...(messages.data?.items ?? [])].sort((a, b) => a.created_at.localeCompare(b.created_at));

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Web chat console</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
            Test the agent without embedding anything. Messages go through the same gate, reply path and Human
            Inbox as WhatsApp, on the web chat channel.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm">
            <Link href={site.data?.demo_path || '/webchat-demo.html'} target="_blank" rel="noreferrer">
              Open the widget demo
            </Link>
          </Button>
          <Button variant="outline" size="sm" onClick={resetConversation}>
            <RefreshCw className="size-4" aria-hidden /> New conversation
          </Button>
        </div>
      </header>

      {notice ? (
        <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          {notice}
        </p>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="flex min-h-[560px] min-w-0 flex-col rounded-xl border bg-card">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <div className="min-w-0">
              <p className="font-medium">{site.data?.display_name || 'Web chat'}</p>
              <p className="truncate text-xs text-muted-foreground">
                {siteKey ? `${siteKey} · ${sessionId.slice(0, 8)}` : 'Loading the site key…'}
              </p>
            </div>
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground" aria-live="polite">
              <span
                className={`size-2 rounded-full ${
                  streamState === 'connected' ? 'bg-emerald-500' : 'bg-slate-400'
                }`}
              />
              {streamState}
            </span>
          </div>
          <div ref={logRef} className="flex-1 space-y-3 overflow-y-auto bg-muted/20 px-4 py-4">
            {site.data?.greeting ? (
              <div className="max-w-[85%] rounded-xl rounded-bl-sm bg-muted px-3 py-2 text-sm">
                <p className="mb-1 text-[11px] font-semibold text-muted-foreground">ai</p>
                {site.data.greeting}
              </div>
            ) : null}
            {live.map((row) => (
              <div
                key={row.id}
                className={`max-w-[85%] rounded-xl px-3 py-2 text-sm ${
                  row.sender === 'customer'
                    ? 'ml-auto rounded-br-sm bg-foreground text-background'
                    : row.status === 'blocked'
                      ? 'rounded-bl-sm bg-amber-100 text-amber-950'
                      : 'rounded-bl-sm bg-muted'
                }`}
              >
                {row.sender !== 'customer' ? (
                  <p className="mb-1 text-[11px] font-semibold opacity-70">{senderLabel[row.sender] || row.sender}</p>
                ) : null}
                {row.text}
              </div>
            ))}
            {live.length === 0 ? (
              <p className="pt-16 text-center text-sm text-muted-foreground">
                Send a message to start the conversation.
              </p>
            ) : null}
          </div>
          <form
            className="flex items-end gap-2 border-t p-3"
            onSubmit={(event) => {
              event.preventDefault();
              const text = draft.trim();
              if (text) send.mutate(text);
            }}
          >
            <Textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder="Write as the visitor"
              maxLength={site.data?.max_message_chars || 2000}
              rows={2}
              aria-label="Visitor message"
            />
            <Button type="submit" disabled={!draft.trim() || send.isPending}>
              Send
            </Button>
          </form>
        </section>

        <section className="flex min-h-[560px] min-w-0 flex-col rounded-xl border bg-card">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
            <div>
              <p className="font-medium">Human Inbox · web chat</p>
              <p className="text-xs text-muted-foreground">
                {thread
                  ? `${thread.mode} mode · generation ${thread.generation}`
                  : conversation
                    ? `Waiting for the first inbox row · ${conversation}`
                    : 'No thread yet'}
              </p>
            </div>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant={thread?.mode === 'human' ? 'default' : 'outline'}
                disabled={!thread || thread.mode === 'human' || changeMode.isPending}
                onClick={() => changeMode.mutate('human')}
              >
                <UserRound className="size-4" aria-hidden /> Take over
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={!thread || thread.mode === 'ai' || changeMode.isPending}
                onClick={() => changeMode.mutate('ai')}
              >
                <ShieldCheck className="size-4" aria-hidden /> Return to AI
              </Button>
            </div>
          </div>

          {thread?.handoff?.reason ? (
            <p className="border-b bg-amber-50 px-4 py-2 text-xs text-amber-900">
              Handoff reason: <span className="font-medium">{thread.handoff.reason}</span>
            </p>
          ) : null}

          <div className="max-h-56 overflow-y-auto border-b px-4 py-2">
            {threadRows.length === 0 ? (
              <p className="py-2 text-xs text-muted-foreground">Threads appear here after the first message.</p>
            ) : (
              <ul className="divide-y text-xs">
                {threadRows.map((row) => (
                  <li key={row.conversation_id} className="flex items-center justify-between gap-3 py-2">
                    <span className="min-w-0 truncate">
                      <span className="font-medium">{row.conversation_id}</span>
                      <span className="ml-2 text-muted-foreground">{row.last_message || '—'}</span>
                    </span>
                    <span className="shrink-0 text-muted-foreground">
                      {senderLabel[row.last_sender || ''] || row.last_sender} · {row.mode}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="flex-1 space-y-2 overflow-y-auto px-4 py-4">
            {inboxRows.length === 0 ? (
              <p className="pt-10 text-center text-sm text-muted-foreground">
                <MessageSquare className="mx-auto mb-2 size-5" aria-hidden />
                Inbox messages for this conversation appear here with sender labels.
              </p>
            ) : (
              inboxRows.map((row) => (
                <div key={row.message_id} className="rounded-lg border px-3 py-2 text-sm">
                  <p className="mb-1 flex items-center gap-2 text-[11px] text-muted-foreground">
                    <span className="rounded bg-muted px-1.5 py-0.5 font-semibold uppercase tracking-wide">
                      {senderLabel[row.sender || ''] || row.direction}
                    </span>
                    <span>{row.direction}</span>
                    <span>{timeOf(row.created_at)}</span>
                    {row.dispatch_status ? <span>{row.dispatch_status}</span> : null}
                  </p>
                  <p className="whitespace-pre-wrap">{row.content || '—'}</p>
                  {row.provider_error ? (
                    <p className="mt-1 break-words text-xs text-destructive" data-testid="inbox-provider-error">
                      {row.provider_error}
                    </p>
                  ) : null}
                </div>
              ))
            )}
          </div>

          <form
            className="flex items-end gap-2 border-t p-3"
            onSubmit={(event) => {
              event.preventDefault();
              const text = staffDraft.trim();
              if (text) staffReply.mutate(text);
            }}
          >
            <Input
              value={staffDraft}
              onChange={(event) => setStaffDraft(event.target.value)}
              placeholder={thread?.mode === 'human' ? 'Reply as staff' : 'Take over to reply as staff'}
              disabled={thread?.mode !== 'human'}
              aria-label="Staff reply"
            />
            <Button type="submit" disabled={!staffDraft.trim() || staffReply.isPending || thread?.mode !== 'human'}>
              Reply
            </Button>
          </form>
        </section>
      </div>

      <section className="rounded-xl border bg-card p-4 text-sm">
        <h2 className="font-medium">Embed this site</h2>
        <p className="mt-1 text-muted-foreground">
          The widget and this console use the same public endpoints. Allowed origins:
        </p>
        <p className="mt-2 font-mono text-xs">{site.data?.allowed_origins?.join(', ') || '—'}</p>
        <pre className="mt-3 overflow-x-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">
          {site.data?.embed_snippet || 'Loading…'}
        </pre>
      </section>
    </div>
  );
}
