'use client';

import { Fragment, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import {
  ArrowLeft,
  Check,
  MessageSquare,
  RefreshCw,
  Search,
  UserRound,
  X,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { StatusBadge } from '@/components/vn/status-badge';
import { ConsoleEmptyIllustration } from '@/components/vn/console-state';
import { ConsentDialog } from '@/components/consent/consent-dialog';
import { ApiError, apiFetch } from '@/lib/api';
import { randomUuid } from '@/lib/uuid';
import { useFmt } from '@/lib/i18n/use-fmt';
import { getSupabase } from '@/lib/supabase';
import { useBusinessSettings } from '@/lib/queries';
import { fetchTeamSelf, type TeamActor } from '@/lib/team';
import {
  FILTERS,
  channelLabel,
  channelShort,
  contactLabel,
  handoffCategoryLabel,
  initialsOf,
  leadTagAriaLabel,
  leadTagLabel,
  leadTagTone,
  matchesChannel,
  matchesSearch,
  nextIndex,
  ownerInitials,
  ownerLabel,
  stateAriaLabel,
  stateLabel,
  stateTone,
  visibleConversations,
  waitingLabel,
  type InboxChannel,
  type InboxConversation,
  type InboxFilter,
  type InboxMessage,
} from '@/lib/inbox-view';

type AuthIdentity = { userId: string; accessToken: string };
type AuthHeader = { Authorization: string };
type ChannelStatus = { channel: InboxChannel; label: string; ready: boolean; reason: string };
type Capabilities = {
  ready: boolean;
  reason?: string;
  identity_mode?: string;
  history_complete: boolean;
  can_change_mode: boolean;
  bound_channels?: InboxChannel[];
  channels?: ChannelStatus[];
  channel_statuses?: ChannelStatus[];
};
type ListResponse = { items: InboxConversation[]; complete: boolean; channels?: ChannelStatus[] };
type MessagesResponse = {
  items: InboxMessage[];
  complete: boolean;
  channel?: string;
  ticket_id?: number | null;
};
type AccessStatus = { entitled: boolean; consent_accepted: boolean; reason: string };

const STATES = new Set(['ai_handling', 'needs_human', 'human', 'closed']);
const CHANNELS = new Set(['webchat', 'whatsapp', 'messenger', 'instagram', 'tiktok']);
const FILTER_KEYS = new Set<InboxFilter>(['all', 'needs_you', 'mine', 'ai_handling', 'closed']);

function filterFromParam(value: string | null): InboxFilter {
  if (value === 'needs_human') return 'needs_you';
  if (value && FILTER_KEYS.has(value as InboxFilter)) return value as InboxFilter;
  return 'all';
}

function validConversation(value: unknown): value is InboxConversation {
  if (!value || typeof value !== 'object') return false;
  const row = value as Record<string, unknown>;
  return (
    typeof row.conversation_id === 'string' &&
    CHANNELS.has(String(row.channel)) &&
    STATES.has(String(row.state)) &&
    typeof row.generation === 'number' &&
    (row.assignee == null ||
      (typeof row.assignee === 'object' &&
        typeof (row.assignee as Record<string, unknown>).id === 'string'))
  );
}

function validList(value: unknown): value is ListResponse {
  if (!value || typeof value !== 'object') return false;
  const row = value as Record<string, unknown>;
  return Array.isArray(row.items) && row.items.every(validConversation);
}

function validMessages(value: unknown): value is MessagesResponse {
  if (!value || typeof value !== 'object') return false;
  const row = value as Record<string, unknown>;
  return (
    Array.isArray(row.items) &&
    row.items.every(
      (item) =>
        item &&
        typeof item === 'object' &&
        typeof (item as Record<string, unknown>).message_id === 'string' &&
        typeof (item as Record<string, unknown>).content === 'string',
    )
  );
}

function phone(id: string): string {
  const digits = id.replace(/\D/g, '');
  if (!digits) return id;
  if (digits.startsWith('62') && digits.length >= 10) {
    return `+62 ${digits.slice(2, 5)}-${digits.slice(5, 9)}-${digits.slice(9)}`;
  }
  return `+${digits}`;
}

function contactDetail(conversation: InboxConversation): string {
  if (conversation.channel === 'whatsapp' && /^\d+$/.test(conversation.conversation_id)) {
    return phone(conversation.conversation_id);
  }
  if (conversation.channel === 'webchat') return conversation.conversation_id;
  return conversation.conversation_id;
}

function leadContextSummary(
  context: Record<string, unknown> | null | undefined,
): [string, string][] {
  if (!context || typeof context !== 'object') return [];
  const rows: [string, string][] = [];
  const goal = typeof context.goal === 'string' ? context.goal.trim() : '';
  if (goal) rows.push(['Goal', goal]);
  const volume = typeof context.message_volume === 'number' ? context.message_volume : 0;
  if (volume > 0) {
    rows.push([
      'Messages',
      `${volume.toLocaleString('en-US')} / ${String(context.message_period ?? 'month')}`,
    ]);
  }
  const scale = typeof context.site_scale === 'number' ? context.site_scale : 0;
  if (scale > 0) {
    rows.push(['Scale', `${scale.toLocaleString('en-US')} ${String(context.site_unit ?? 'units')}`]);
  }
  if (typeof context.meta_ready === 'boolean') {
    rows.push(['Meta readiness', context.meta_ready ? 'Ready' : 'Not ready']);
  }
  return rows;
}

function replyError(error: unknown): string {
  const status = error instanceof ApiError ? error.status : 0;
  if (status === 409) return 'The conversation changed elsewhere. It was reloaded; try again.';
  if (status === 422) return 'Write a message first (up to 4,000 characters).';
  if (status === 503) return 'The inbox is unavailable right now. Try again shortly.';
  return "The reply couldn't be sent. Check your connection and try again.";
}

export default function InboxPage() {
  const [identity, setIdentity] = useState<AuthIdentity | null>(null);
  useEffect(() => {
    let active = true;
    let changes = 0;
    const auth = getSupabase().auth;
    const apply = (session: { user?: { id?: string }; access_token?: string } | null) => {
      if (!active) return;
      const userId = session?.user?.id;
      const accessToken = session?.access_token;
      setIdentity(userId && accessToken ? { userId, accessToken } : null);
    };
    const { data } = auth.onAuthStateChange((_event, session) => {
      changes += 1;
      apply(session);
    });
    void auth
      .getSession()
      .then(({ data: initial }) => {
        if (changes === 0) apply(initial.session);
      })
      .catch(() => {
        if (changes === 0) apply(null);
      });
    return () => {
      active = false;
      data.subscription.unsubscribe();
    };
  }, []);
  // Keyed subtree clears selection, filters, notices and pending mutations on account switch.
  return identity ? (
    <Suspense fallback={null}>
      <InboxWorkspace key={identity.userId} identity={identity} />
    </Suspense>
  ) : null;
}

function InboxWorkspace({ identity }: { identity: AuthIdentity }) {
  const team = useQuery({ queryKey: ['team-self'], queryFn: fetchTeamSelf, retry: false });
  if (!team.data?.actor) {
    return (
      <p role="status" className="p-4 text-sm text-muted-foreground sm:p-5">
        {team.isPending ? 'Loading inbox…' : "The inbox isn't available for this account."}
      </p>
    );
  }
  return <OperationalInbox identity={identity} actor={team.data.actor} />;
}

function OperationalInbox({ identity, actor }: { identity: AuthIdentity; actor: TeamActor }) {
  const owner = actor.role === 'owner';
  const business = useBusinessSettings().data;
  const fmt = useFmt();
  const sp = useSearchParams();
  const client = useQueryClient();
  const auth: AuthHeader = { Authorization: `Bearer ${identity.accessToken}` };
  const [selectedId, setSelectedId] = useState<string | null>(() => sp.get('c'));
  const [filter, setFilter] = useState<InboxFilter>(() => filterFromParam(sp.get('filter')));
  const [channel, setChannel] = useState<InboxChannel | 'all'>('all');
  const [query, setQuery] = useState('');
  const [notice, setNotice] = useState('');
  const [consentOpen, setConsentOpen] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const listRef = useRef<HTMLDivElement | null>(null);
  const threadRef = useRef<HTMLElement | null>(null);
  const rowRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const select = (id: string | null) => {
    setNotice('');
    setSelectedId(id);
    const params = new URLSearchParams();
    if (id) params.set('c', id);
    if (filter !== 'all') params.set('filter', filter);
    const qs = params.toString();
    window.history.replaceState(null, '', qs ? `/inbox?${qs}` : '/inbox');
  };

  const capability = useQuery({
    queryKey: ['inbox-capabilities', identity.userId],
    queryFn: () => apiFetch<Capabilities>('/api/inbox/capabilities', { headers: auth }),
    retry: false,
    refetchInterval: 15000,
  });
  const ready = capability.data?.ready === true;
  const status = useQuery({
    queryKey: ['inbox-access-status', identity.userId],
    queryFn: () => apiFetch<AccessStatus>('/api/inbox/status', { headers: auth }),
    enabled: owner,
    retry: false,
    refetchInterval: 30000,
  });
  const conversations = useQuery({
    queryKey: ['inbox-conversations', identity.userId],
    queryFn: async () => {
      const value = await apiFetch<unknown>('/api/inbox/conversations', { headers: auth });
      if (!validList(value)) throw new Error('Invalid conversation list');
      return value;
    },
    enabled: ready,
    retry: false,
    refetchInterval: 8000,
  });
  const items = conversations.data?.items ?? [];
  const selected = items.find((item) => item.conversation_id === selectedId) ?? null;
  const messages = useQuery({
    queryKey: ['inbox-messages', identity.userId, selectedId, selected?.channel],
    queryFn: async () => {
      const value = await apiFetch<unknown>('/api/inbox/messages', {
        headers: auth,
        params: { conversation_id: selectedId ?? undefined, channel: selected?.channel },
      });
      if (!validMessages(value)) throw new Error('Invalid message history');
      return value;
    },
    enabled: ready && Boolean(selected),
    retry: false,
    refetchInterval: 8000,
  });

  const channelStatuses =
    capability.data?.channel_statuses ?? conversations.data?.channels ?? [];
  const channelsInUse = useMemo(() => {
    const seen = new Set<InboxChannel>();
    for (const item of items) seen.add(item.channel);
    return [...seen];
  }, [items]);
  const visible = useMemo(
    () => visibleConversations(items, filter, channel, query, identity.userId),
    [items, filter, channel, query, identity.userId],
  );
  const counts = useMemo(() => {
    const base = items.filter((item) => matchesChannel(item, channel) && matchesSearch(item, query));
    return {
      all: base.length,
      needs_you: base.filter((item) => item.state === 'needs_human').length,
      mine: base.filter((item) => item.assignee?.id === identity.userId).length,
      ai_handling: base.filter((item) => item.state === 'ai_handling').length,
      closed: base.filter((item) => item.state === 'closed').length,
    } satisfies Record<InboxFilter, number>;
  }, [items, channel, query, identity.userId]);

  const patchConversation = (updated: InboxConversation) => {
    client.setQueryData<ListResponse>(['inbox-conversations', identity.userId], (old) =>
      old
        ? {
            ...old,
            items: old.items.map((item) =>
              item.conversation_id === updated.conversation_id
                ? {
                    ...item,
                    state: updated.state,
                    mode: updated.mode,
                    generation: updated.generation,
                    assignee: updated.assignee,
                    handoff_reason: updated.handoff_reason,
                    handoff_category: updated.handoff_category,
                    waiting_since: updated.waiting_since,
                  }
                : item,
            ),
          }
        : old,
    );
  };

  const transition = useMutation({
    mutationFn: async (target: 'take_over' | 'return_to_ai' | 'close') => {
      if (!selected) throw new Error('No conversation selected');
      const nextState = target === 'take_over' ? 'human' : target === 'close' ? 'closed' : 'ai_handling';
      const result = await apiFetch<InboxConversation>('/api/inbox/state', {
        method: 'POST',
        headers: auth,
        body: JSON.stringify({
          conversation_id: selected.conversation_id,
          channel: selected.channel,
          state: nextState,
          expected_generation: selected.generation,
        }),
      });
      if (!result?.conversation_id || !STATES.has(String(result.state))) {
        throw new Error('Unconfirmed state change');
      }
      return result;
    },
    onSuccess: (result) => {
      patchConversation(result);
      setNotice(
        result.state === 'human'
          ? 'You own this conversation. The AI will stay silent until you hand it back.'
          : result.state === 'closed'
            ? 'Conversation closed.'
            : 'Handed back to the AI. It answers new messages only.',
      );
      void client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] });
    },
    onError: (error) => {
      setNotice(
        error instanceof ApiError && error.status === 409
          ? 'Someone else changed this conversation. The list was reloaded.'
          : "The conversation state couldn't be saved.",
      );
      void client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] });
    },
  });

  const assign = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error('No conversation selected');
      const result = await apiFetch<InboxConversation>('/api/inbox/assign', {
        method: 'POST',
        headers: auth,
        body: JSON.stringify({
          conversation_id: selected.conversation_id,
          channel: selected.channel,
          staff_id: identity.userId,
          expected_generation: selected.generation,
        }),
      });
      if (!result?.conversation_id || result.state !== 'human') throw new Error('Unconfirmed assignment');
      return result;
    },
    onSuccess: (result) => {
      patchConversation(result);
      setNotice(`Assigned to ${result.assignee?.name ?? 'you'}.`);
      void client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] });
    },
    onError: () => setNotice("The assignment couldn't be saved."),
  });

  const send = useMutation({
    mutationFn: async (text: string) => {
      if (!selected || selected.state !== 'human') throw new Error('Take over first');
      const result = await apiFetch<{ message_id: string; status: string }>('/api/inbox/reply', {
        method: 'POST',
        headers: auth,
        body: JSON.stringify({
          conversation_id: selected.conversation_id,
          channel: selected.channel,
          text,
          idempotency_key: randomUuid(),
        }),
      });
      if (typeof result?.message_id !== 'string' || !result.message_id) throw new Error('Unconfirmed reply');
      return result;
    },
    onSuccess: () => {
      setDrafts((current) => ({ ...current, [selected?.conversation_id ?? '']: '' }));
      setNotice('Reply sent.');
      void client.invalidateQueries({ queryKey: ['inbox-messages', identity.userId] });
      void client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] });
      void messages.refetch();
    },
    onError: (error) => setNotice(replyError(error)),
  });

  const moveInList = (delta: number) => {
    if (!visible.length) return;
    const current = visible.findIndex((item) => item.conversation_id === selectedId);
    const index = nextIndex(current, visible.length, delta);
    if (index >= 0) {
      const next = visible[index];
      select(next.conversation_id);
      rowRefs.current[next.conversation_id]?.focus();
    }
  };

  const focusThread = () => threadRef.current?.focus();
  const focusList = () => rowRefs.current[selectedId ?? '']?.focus() ?? listRef.current?.focus();

  const consentMissing = owner && status.data?.entitled === true && status.data?.consent_accepted === false;
  const whatsappBound =
    (capability.data?.bound_channels ?? channelStatuses.filter((row) => row.ready).map((row) => row.channel)).includes(
      'whatsapp',
    );

  if (capability.isPending) {
    return (
      <p role="status" className="p-4 text-sm text-muted-foreground sm:p-5">
        Loading inbox…
      </p>
    );
  }
  if (capability.isError) {
    return (
      <div role="alert" className="m-4 rounded-xl border border-border bg-card p-6 sm:m-5">
        <p role="alert">The inbox couldn&apos;t be loaded.</p>
        <Button variant="outline" className="mt-3 min-h-11" onClick={() => capability.refetch()}>
          <RefreshCw aria-hidden /> Try again
        </Button>
      </div>
    );
  }
  if (!ready) {
    return (
      <section className="m-4 rounded-xl border border-border bg-card p-6 sm:m-5">
        <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center">
          <ConsoleEmptyIllustration kind="empty" />
          <div>
            <h2 className="font-semibold">No channel is connected yet</h2>
            <p className="mt-2 max-w-xl text-sm text-muted-foreground">
              The inbox shows conversations from every connected channel. Connect web chat or WhatsApp to receive the
              first one.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button variant="outline" className="min-h-11" onClick={() => capability.refetch()}>
                <RefreshCw aria-hidden /> Try again
              </Button>
              {owner && (
                <Button asChild className="min-h-11">
                  <Link href="/connect">Connect a channel</Link>
                </Button>
              )}
            </div>
          </div>
        </div>
      </section>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      {consentMissing && whatsappBound && (
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-warning-solid/30 bg-warning-soft px-5 py-3 text-sm">
          <p>
            <strong className="font-medium">WhatsApp AI Inbox consent is not recorded.</strong>{' '}
            WhatsApp messages wait for a teammate until you accept the current notice. Web chat keeps working.
          </p>
          <Button size="sm" className="min-h-11" onClick={() => setConsentOpen(true)}>
            Review consent
          </Button>
        </div>
      )}

      <section
        className="inbox-ai-workspace flex min-h-0 flex-1 flex-col"
        data-testid="inbox-ai-workspace"
      >
        <div
          className="inbox-ai min-h-0 flex-1"
          data-mobile={selected ? 'thread' : 'list'}
          data-has-selection={selected ? 'true' : 'false'}
        >
          {/* Left: filters, search, conversation list */}
          <section className="inbox-ai-pane inbox-ai-list" aria-label="Conversations">
            <div className="inbox-ai-list-head">
              <h1 className="inbox-ai-title">Inbox</h1>
              <p className="inbox-ai-subtitle">Every channel, one queue. The AI answers until a teammate takes over.</p>
              <div className="search-input">
                <Search size={14} aria-hidden />
                <input
                  type="search"
                  aria-label="Search conversations"
                  placeholder="Search contact or message"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                />
              </div>
              <div className="inbox-ai-filters" role="group" aria-label="Filter conversations">
                {FILTERS.map((tab) => (
                  <button
                    key={tab.key}
                    type="button"
                    className="inbox-ai-chip"
                    aria-pressed={filter === tab.key}
                    data-active={filter === tab.key ? 'true' : 'false'}
                    onClick={() => setFilter(tab.key)}
                    data-testid={`inbox-filter-${tab.key}`}
                  >
                    {tab.label}
                    <span className="vn-tnum">{counts[tab.key]}</span>
                  </button>
                ))}
              </div>
              <div className="inbox-ai-channels" role="group" aria-label="Filter by channel">
                <button
                  type="button"
                  className="inbox-ai-channel"
                  aria-pressed={channel === 'all'}
                  data-active={channel === 'all' ? 'true' : 'false'}
                  onClick={() => setChannel('all')}
                >
                  All channels
                </button>
                {(channelsInUse.length ? channelsInUse : channelStatuses.filter((row) => row.ready).map((row) => row.channel)).map(
                  (value) => (
                    <button
                      key={value}
                      type="button"
                      className="inbox-ai-channel"
                      aria-pressed={channel === value}
                      data-active={channel === value ? 'true' : 'false'}
                      onClick={() => setChannel(value)}
                      data-testid={`inbox-channel-${value}`}
                    >
                      <span aria-hidden>{channelShort(value)}</span>
                      {channelLabel(value)}
                    </button>
                  ),
                )}
              </div>
            </div>

            <div
              ref={listRef}
              className="inbox-ai-rows"
              role="listbox"
              aria-label="Conversation list"
              tabIndex={0}
              onKeyDown={(event) => {
                if (event.key === 'ArrowDown') {
                  event.preventDefault();
                  moveInList(1);
                } else if (event.key === 'ArrowUp') {
                  event.preventDefault();
                  moveInList(-1);
                } else if (event.key === 'ArrowRight') {
                  event.preventDefault();
                  focusThread();
                }
              }}
            >
              {conversations.isPending ? (
                <div className="space-y-2 p-3" aria-hidden>
                  <span className="skeleton skeleton--row block" />
                  <span className="skeleton skeleton--row block" />
                  <span className="skeleton skeleton--row block" />
                </div>
              ) : conversations.isError ? (
                <div className="p-3 text-sm" role="alert">
                  <p>The conversation list couldn&apos;t be loaded.</p>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="mt-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    onClick={() => conversations.refetch()}
                  >
                    Try again
                  </Button>
                </div>
              ) : visible.length === 0 ? (
                <div className="inbox-ai-empty-list">
                  <MessageSquare className="mx-auto size-5" aria-hidden />
                  <p>
                    {items.length === 0
                      ? 'No conversations yet. New messages from any connected channel appear here.'
                      : 'No conversations match this view.'}
                  </p>
                  {(query || filter !== 'all' || channel !== 'all') && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      onClick={() => {
                        setQuery('');
                        setFilter('all');
                        setChannel('all');
                      }}
                    >
                      Clear search and filters
                    </Button>
                  )}
                </div>
              ) : (
                visible.map((item) => (
                  <ConversationRow
                    key={`${item.channel}:${item.conversation_id}`}
                    conversation={item}
                    active={selectedId === item.conversation_id}
                    buttonRef={(node) => {
                      rowRefs.current[item.conversation_id] = node;
                    }}
                    onSelect={() => select(item.conversation_id)}
                    onOpenThread={focusThread}
                  />
                ))
              )}
            </div>
            {conversations.data?.complete === false && (
              <p className="inbox-ai-partial">Showing the {items.length} most recent conversations.</p>
            )}
          </section>

          {/* Middle: thread + composer. Always rendered to keep the pane from jumping. */}
          <section
            ref={threadRef}
            className="inbox-ai-pane inbox-ai-thread"
            aria-label={selected ? `Conversation with ${contactLabel(selected)}` : 'Conversation'}
            tabIndex={-1}
            onKeyDown={(event) => {
              if (event.key === 'ArrowLeft') {
                event.preventDefault();
                focusList();
              }
            }}
          >
            {selected ? (
              <>
                <ThreadHeader
                  conversation={selected}
                  isMe={selected.assignee?.id === identity.userId}
                  busy={transition.isPending || assign.isPending}
                  fmt={fmt}
                  onBack={() => select(null)}
                  onTakeOver={() => transition.mutate('take_over')}
                  onReturnToAi={() => transition.mutate('return_to_ai')}
                  onClose={() => transition.mutate('close')}
                  onAssign={() => assign.mutate()}
                />
                {selected.state === 'needs_human' && (
                  <div className="takeover-banner" data-testid="inbox-handoff">
                    <p>
                      <strong className="font-medium">AI handed this conversation to your team.</strong>{' '}
                      {handoffCategoryLabel(selected.handoff_category)}
                      {selected.handoff_reason ? ` · ${selected.handoff_reason.replaceAll('_', ' ')}` : ''}
                    </p>
                    <p className="text-muted-foreground">
                      Take over to reply, or hand it back to the AI if it may continue.
                    </p>
                  </div>
                )}
                {notice && (
                  <p role="status" className="inbox-ai-notice">
                    {notice}
                  </p>
                )}
                <ThreadMessages
                  conversation={selected}
                  messages={messages}
                  fmt={fmt}
                />
                <Composer
                  conversation={selected}
                  draft={drafts[selected.conversation_id] ?? ''}
                  onDraft={(text) =>
                    setDrafts((current) => ({ ...current, [selected.conversation_id]: text }))
                  }
                  sending={send.isPending}
                  onTakeOver={() => transition.mutate('take_over')}
                  onSend={(text) => send.mutate(text)}
                />
              </>
            ) : items.length === 0 ? (
              <div className="inbox-ai-thread-placeholder inbox-ai-thread-placeholder--ready" role="status">
                <ConsoleEmptyIllustration
                  kind="empty"
                  className="h-[120px] w-auto sm:h-[136px] sm:w-auto"
                />
                <div className="max-w-md space-y-1.5">
                  <h2 className="inbox-ai-placeholder-title">Inbox ready for conversations</h2>
                  <p className="inbox-ai-placeholder-body">
                    When customers message a connected channel, the conversation appears here. The AI
                    answers until a teammate takes over.
                  </p>
                </div>
                {channelStatuses.length > 0 && (
                  <div className="inbox-ai-readiness" aria-label="Channel readiness">
                    {channelStatuses.map((row) => (
                      <Badge
                        key={row.channel}
                        variant={row.ready ? 'qualified' : 'secondary'}
                        className="rounded-full font-medium"
                        data-testid={`inbox-readiness-${row.channel}`}
                      >
                        {row.label}
                        <span className="ml-1 font-normal">
                          {row.ready ? 'Ready' : 'Not connected'}
                        </span>
                      </Badge>
                    ))}
                  </div>
                )}
                {owner && channelStatuses.some((row) => !row.ready) && (
                  <Button asChild variant="outline" size="sm" className="min-h-11">
                    <Link href="/connect">Connect a channel</Link>
                  </Button>
                )}
                {!owner && channelStatuses.some((row) => !row.ready) && (
                  <p className="text-xs">Ask a workspace owner to connect a channel.</p>
                )}
              </div>
            ) : (
              <div className="inbox-ai-thread-placeholder" role="status">
                <MessageSquare className="size-6" aria-hidden />
                <p className="inbox-ai-placeholder-title">Select a conversation to read it and reply.</p>
                <p className="text-xs">Keyboard: ↑ ↓ to move, → to open the thread, ← to return to the list.</p>
              </div>
            )}
          </section>

          {/* Right: context inspector only when a conversation is selected. Hidden below 1280px. */}
          {selected && (
            <aside className="inbox-ai-pane inbox-ai-context" aria-label="Conversation details">
              <ConversationContext
                conversation={selected}
                messages={messages.data}
                businessHours={business?.business_hours ?? null}
                channelStatuses={channelStatuses}
                fmt={fmt}
              />
            </aside>
          )}
        </div>
      </section>

      <ConsentDialog
        open={consentOpen}
        onOpenChange={setConsentOpen}
        tenantId={business?.tenant_id ?? null}
        onAccepted={() => {
          void client.invalidateQueries({ queryKey: ['inbox-capabilities', identity.userId] });
          void client.invalidateQueries({ queryKey: ['inbox-access-status', identity.userId] });
          void client.invalidateQueries({ queryKey: ['inbox-conversations', identity.userId] });
        }}
      />
    </div>
  );
}

function ConversationRow({
  conversation,
  active,
  buttonRef,
  onSelect,
  onOpenThread,
}: {
  conversation: InboxConversation;
  active: boolean;
  buttonRef: (node: HTMLButtonElement | null) => void;
  onSelect: () => void;
  onOpenThread: () => void;
}) {
  const waiting = waitingLabel(conversation.waiting_since);
  const leadLabel = leadTagLabel(conversation.lead_tag);
  const leadTone = leadTagTone(conversation.lead_tag);
  return (
    <button
      ref={buttonRef}
      type="button"
      role="option"
      className="inbox-ai-row"
      aria-selected={active}
      data-active={active ? 'true' : 'false'}
      onClick={onSelect}
      onDoubleClick={onOpenThread}
      data-testid={`inbox-row-${conversation.conversation_id}`}
    >
      <span className="inbox-ai-avatar" aria-hidden>
        {initialsOf(contactLabel(conversation))}
      </span>
      <span className="inbox-ai-row-main">
        <span className="inbox-ai-row-top">
          <span className="inbox-ai-row-name">{contactLabel(conversation)}</span>
          <time
            className="inbox-ai-row-time"
            dateTime={conversation.waiting_since ?? undefined}
            title={conversation.waiting_since ? `Waiting since ${conversation.waiting_since}` : 'No waiting time'}
          >
            {waiting}
          </time>
        </span>
        <span className="inbox-ai-row-meta">
          <span className="inbox-ai-channel-chip" data-channel={conversation.channel}>
            <span aria-hidden>{channelShort(conversation.channel)}</span>
            {channelLabel(conversation.channel)}
          </span>
          <StatusBadge variant={stateTone(conversation.state)} aria-label={stateAriaLabel(conversation.state)}>
            {stateLabel(conversation.state)}
          </StatusBadge>
          {leadLabel && leadTone && (
            <Badge
              variant={leadTone}
              className="rounded-full"
              aria-label={leadTagAriaLabel(conversation.lead_tag)}
              data-testid={`inbox-lead-tag-${conversation.conversation_id}`}
            >
              {leadLabel}
            </Badge>
          )}
        </span>
        {conversation.last_message && (
          <span className="inbox-ai-row-preview">
            {conversation.last_sender && conversation.last_sender !== 'customer'
              ? `${conversation.last_sender === 'ai' ? 'AI' : 'Team'}: `
              : ''}
            {conversation.last_message}
          </span>
        )}
        <span className="inbox-ai-row-owner">
          <span className="inbox-ai-owner-initials" aria-hidden>
            {ownerInitials(conversation)}
          </span>
          {conversation.state === 'ai_handling' ? 'AI is handling this' : ownerLabel(conversation)}
        </span>
      </span>
    </button>
  );
}

function ThreadHeader({
  conversation,
  isMe,
  busy,
  fmt,
  onBack,
  onTakeOver,
  onReturnToAi,
  onClose,
  onAssign,
}: {
  conversation: InboxConversation;
  isMe: boolean;
  busy: boolean;
  fmt: ReturnType<typeof useFmt>;
  onBack: () => void;
  onTakeOver: () => void;
  onReturnToAi: () => void;
  onClose: () => void;
  onAssign: () => void;
}) {
  const closed = conversation.state === 'closed';
  const human = conversation.state === 'human';
  const waiting = waitingLabel(conversation.waiting_since);
  return (
    <header className="inbox-ai-thread-head">
      <div className="inbox-ai-thread-title">
        <Button
          variant="ghost"
          size="icon"
          className="size-11 shrink-0 min-[901px]:hidden"
          aria-label="Back to conversation list"
          onClick={onBack}
        >
          <ArrowLeft aria-hidden />
        </Button>
        <span className="inbox-ai-avatar inbox-ai-avatar--thread" aria-hidden>
          {initialsOf(contactLabel(conversation))}
        </span>
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h2 className="truncate text-[15px] font-semibold">{contactLabel(conversation)}</h2>
            <StatusBadge variant={stateTone(conversation.state)} aria-label={stateAriaLabel(conversation.state)}>
              {stateLabel(conversation.state)}
            </StatusBadge>
            {leadTagLabel(conversation.lead_tag) && leadTagTone(conversation.lead_tag) && (
              <Badge
                variant={leadTagTone(conversation.lead_tag) ?? 'secondary'}
                className="rounded-full"
                aria-label={leadTagAriaLabel(conversation.lead_tag)}
                data-testid="inbox-thread-lead-tag"
              >
                {leadTagLabel(conversation.lead_tag)}
              </Badge>
            )}
          </div>
          <p className="inbox-ai-thread-sub">
            <span className="inbox-ai-channel-chip" data-channel={conversation.channel}>
              <span aria-hidden>{channelShort(conversation.channel)}</span>
              {channelLabel(conversation.channel)}
            </span>
            <span aria-hidden>·</span>
            <span>{conversation.state === 'ai_handling' ? 'Owned by AI' : `Owned by ${ownerLabel(conversation)}`}</span>
            <span aria-hidden>·</span>
            <span>Waiting {waiting}</span>
            {conversation.waiting_since && (
              <span className="text-muted-foreground"> (since {fmt.dateTime(conversation.waiting_since)})</span>
            )}
          </p>
        </div>
      </div>
      <div className="inbox-ai-thread-actions" role="group" aria-label="Conversation ownership">
        {!isMe && !closed && (
          <Button size="sm" variant="outline" className="min-h-11" onClick={onAssign} disabled={busy}>
            <UserRound aria-hidden /> Assign to me
          </Button>
        )}
        {(conversation.state === 'ai_handling' || conversation.state === 'needs_human') && (
          <Button size="sm" className="min-h-11" onClick={onTakeOver} disabled={busy} data-testid="inbox-takeover">
            <UserRound aria-hidden /> Take over
          </Button>
        )}
        {human && (
          <Button
            size="sm"
            variant="outline"
            className="min-h-11"
            onClick={onReturnToAi}
            disabled={busy}
            data-testid="inbox-return-ai"
          >
            Return to AI
          </Button>
        )}
        {conversation.state === 'needs_human' && (
          <Button size="sm" variant="outline" className="min-h-11" onClick={onReturnToAi} disabled={busy}>
            Return to AI
          </Button>
        )}
        {!closed ? (
          <Button size="sm" variant="ghost" className="min-h-11" onClick={onClose} disabled={busy} data-testid="inbox-close">
            <X aria-hidden /> Close
          </Button>
        ) : (
          <Button size="sm" variant="outline" className="min-h-11" onClick={onReturnToAi} disabled={busy}>
            Reopen for AI
          </Button>
        )}
      </div>
    </header>
  );
}

function ThreadMessages({
  conversation,
  messages,
  fmt,
}: {
  conversation: InboxConversation;
  messages: UseQueryResult<MessagesResponse, Error>;
  fmt: ReturnType<typeof useFmt>;
}) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const stick = useRef(true);
  const sorted = useMemo(
    () =>
      [...(messages.data?.items ?? [])].sort(
        (a, b) => Date.parse(a.created_at) - Date.parse(b.created_at),
      ),
    [messages.data?.items],
  );
  useEffect(() => {
    const node = scrollRef.current;
    if (node && stick.current) node.scrollTop = node.scrollHeight;
  }, [sorted.length, conversation.conversation_id]);
  return (
    <div
      ref={scrollRef}
      className="inbox-ai-messages"
      onScroll={(event) => {
        const node = event.currentTarget;
        stick.current = node.scrollHeight - node.scrollTop - node.clientHeight < 80;
      }}
      aria-live="polite"
    >
      {messages.isPending ? (
        <div className="space-y-2" aria-hidden>
          <span className="skeleton skeleton--row block w-2/3" />
          <span className="skeleton skeleton--row ml-auto block w-1/2" />
          <span className="skeleton skeleton--row block w-3/5" />
        </div>
      ) : messages.isError ? (
        <div role="alert" className="text-sm">
          <p>The message history couldn&apos;t be loaded.</p>
          <Button variant="outline" className="mt-2 min-h-11" onClick={() => messages.refetch()}>
            Try again
          </Button>
        </div>
      ) : sorted.length === 0 ? (
        <p className="inbox-ai-thread-placeholder-text">No messages yet.</p>
      ) : (
        <ol className="space-y-2">
          {sorted.map((message) => {
            const outgoing = message.direction === 'outgoing';
            const sender = message.sender === 'ai' ? 'AI' : message.sender === 'customer' ? 'Customer' : 'Team';
            return (
              <li key={message.message_id} className={outgoing ? 'flex justify-end' : 'flex justify-start'}>
                <article className={`bubble ${outgoing ? 'bubble--out' : 'bubble--in'}`}>
                  <p className="whitespace-pre-wrap break-words leading-snug">{message.content || '—'}</p>
                  <p className="mt-1 flex items-center justify-end gap-1.5 text-[11px] text-muted-foreground">
                    <span className="font-medium text-foreground/80">{sender}</span>
                    <time dateTime={message.created_at} title={fmt.dateTime(message.created_at)}>
                      {fmt.time(message.created_at)}
                    </time>
                    {message.dispatch_status && <span>({message.dispatch_status})</span>}
                  </p>
                </article>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function Composer({
  conversation,
  draft,
  onDraft,
  sending,
  onTakeOver,
  onSend,
}: {
  conversation: InboxConversation;
  draft: string;
  onDraft: (text: string) => void;
  sending: boolean;
  onTakeOver: () => void;
  onSend: (text: string) => void;
}) {
  const human = conversation.state === 'human';
  const closed = conversation.state === 'closed';
  const text = draft.trim();
  return (
    <form
      className="inbox-ai-composer"
      onSubmit={(event) => {
        event.preventDefault();
        if (human && text && !sending) onSend(text);
      }}
    >
      {!human && (
        <p className="inbox-ai-composer-hint" data-testid="inbox-takeover-hint">
          {closed
            ? 'This conversation is closed. Reopen it for the AI or take it over to reply.'
            : 'Take over this conversation to reply as a teammate. The AI keeps answering until you do.'}
        </p>
      )}
      <div className="flex items-end gap-2">
        <textarea
          value={draft}
          onChange={(event) => onDraft(event.target.value)}
          maxLength={4000}
          rows={2}
          disabled={!human}
          aria-label="Reply to the customer"
          placeholder={human ? 'Write a reply…' : 'Take over to reply'}
          className="inbox-ai-textarea"
          data-testid="inbox-composer"
        />
        {human ? (
          <Button type="submit" className="min-h-11 shrink-0" loading={sending} disabled={!text} data-testid="inbox-send">
            Send
          </Button>
        ) : (
          <Button type="button" className="min-h-11 shrink-0" onClick={onTakeOver} disabled={closed}>
            <Check aria-hidden /> Take over
          </Button>
        )}
      </div>
      <p className="inbox-ai-composer-note">
        Replies are recorded in this history. The AI stays silent while a teammate owns the conversation.
      </p>
    </form>
  );
}

function ConversationContext({
  conversation,
  messages,
  businessHours,
  channelStatuses,
  fmt,
}: {
  conversation: InboxConversation;
  messages?: MessagesResponse;
  businessHours: string | null;
  channelStatuses: ChannelStatus[];
  fmt: ReturnType<typeof useFmt>;
}) {
  const channelState = channelStatuses.find((row) => row.channel === conversation.channel);
  const ticket = messages?.ticket_id ?? null;
  return (
    <div className="inbox-ai-context-body">
      <section>
        <h3 className="inbox-ai-context-heading">Contact</h3>
        <p className="text-sm font-semibold">{contactLabel(conversation)}</p>
        <dl className="inbox-ai-kv">
          <dt>Contact</dt>
          <dd>{contactDetail(conversation)}</dd>
          <dt>Channel</dt>
          <dd>
            {channelLabel(conversation.channel)}
            {channelState ? ` · ${channelState.ready ? 'connected' : 'not connected'}` : ''}
          </dd>
          <dt>Owner</dt>
          <dd>{conversation.state === 'ai_handling' ? 'AI' : ownerLabel(conversation)}</dd>
          <dt>Business hours</dt>
          <dd>{businessHours || 'Not set'}</dd>
          <dt>Last activity</dt>
          <dd>{conversation.last_message_at ? fmt.dateTime(conversation.last_message_at) : '—'}</dd>
          <dt>Waiting</dt>
          <dd>
            {waitingLabel(conversation.waiting_since)}
            {conversation.waiting_since ? ` · ${fmt.dateTime(conversation.waiting_since)}` : ''}
          </dd>
        </dl>
        {conversation.opt_out && <p className="inbox-ai-flag">Customer asked to stop. AI stays silent.</p>}
        {conversation.ai_disabled && <p className="inbox-ai-flag">AI replies are off for this conversation.</p>}
      </section>

      <section>
        <h3 className="inbox-ai-context-heading">Lead</h3>
        {leadTagLabel(conversation.lead_tag) && leadTagTone(conversation.lead_tag) ? (
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <Badge
              variant={leadTagTone(conversation.lead_tag) ?? 'secondary'}
              className="rounded-full"
              aria-label={leadTagAriaLabel(conversation.lead_tag)}
              data-testid="inbox-context-lead-tag"
            >
              {leadTagLabel(conversation.lead_tag)}
            </Badge>
            <span className="text-muted-foreground">Sales Lite</span>
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">
            Not classified yet. The first message can be triaged automatically.
          </p>
        )}
        {leadContextSummary(conversation.lead_context).length > 0 && (
          <dl className="inbox-ai-kv">
            {leadContextSummary(conversation.lead_context).map(([label, value]) => (
              <Fragment key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </Fragment>
            ))}
          </dl>
        )}
      </section>

      <section>
        <h3 className="inbox-ai-context-heading">Handoff</h3>
        {conversation.state === 'ai_handling' ? (
          <p className="text-sm text-muted-foreground">The AI is answering. It will hand off when it cannot continue.</p>
        ) : !conversation.handoff_reason ? (
          <p className="text-sm text-muted-foreground">
            {conversation.state === 'closed'
              ? 'No handoff reason recorded. This conversation was closed by a teammate.'
              : 'No handoff reason recorded. A teammate took this conversation over directly.'}
          </p>
        ) : (
          <p className="text-sm">
            {handoffCategoryLabel(conversation.handoff_category)}
            {conversation.handoff_reason ? (
              <span className="text-muted-foreground"> · {conversation.handoff_reason.replaceAll('_', ' ')}</span>
            ) : null}
          </p>
        )}
      </section>

      <section>
        <h3 className="inbox-ai-context-heading">Linked request</h3>
        {ticket ? (
          <Link href={`/reservations?ticket=${ticket}`} className="text-sm font-medium underline">
            Request #{ticket}
          </Link>
        ) : (
          <p className="text-sm text-muted-foreground">No request was recorded from this conversation.</p>
        )}
      </section>

      <section>
        <h3 className="inbox-ai-context-heading">State</h3>
        <p className="text-sm">
          <StatusBadge variant={stateTone(conversation.state)} aria-label={stateAriaLabel(conversation.state)}>
            {stateLabel(conversation.state)}
          </StatusBadge>
        </p>
        <p className="mt-2 text-xs text-muted-foreground">
          AI handling → needs a human → assigned to a teammate → closed. Assigning always makes a teammate the owner.
        </p>
      </section>
    </div>
  );
}
