'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { useMutation, useQuery, useQueryClient, type UseMutationResult, type UseQueryResult } from '@tanstack/react-query';
import { ApiError, apiFetch } from '@/lib/api';
import { randomUuid } from '@/lib/uuid';
import { getSupabase } from '@/lib/supabase';
import { useBusinessSettings } from '@/lib/queries';
import { fetchTeamSelf, type TeamActor } from '@/lib/team';
import {
  matchesChannel,
  matchesSearch,
  visibleConversations,
  type InboxChannel,
  type InboxConversation,
  type InboxFilter,
  type InboxMessage,
} from '@/lib/inbox-view';

export type AuthIdentity = { userId: string; accessToken: string };
type AuthHeader = { Authorization: string };
export type ChannelStatus = { channel: InboxChannel; label: string; ready: boolean; reason: string };
export type Capabilities = {
  ready: boolean;
  reason?: string;
  identity_mode?: string;
  history_complete: boolean;
  can_change_mode: boolean;
  bound_channels?: InboxChannel[];
  channels?: ChannelStatus[];
  channel_statuses?: ChannelStatus[];
};
export type ListResponse = { items: InboxConversation[]; complete: boolean; channels?: ChannelStatus[] };
export type MessagesResponse = {
  items: InboxMessage[];
  complete: boolean;
  channel?: string;
  ticket_id?: number | null;
};
export type AccessStatus = { entitled: boolean; consent_accepted: boolean; reason: string };

const STATES = new Set(['ai_handling', 'needs_human', 'human', 'closed']);
const CHANNELS = new Set(['webchat', 'whatsapp', 'messenger', 'instagram', 'tiktok']);
const FILTER_KEYS = new Set<InboxFilter>(['all', 'needs_you', 'mine', 'ai_handling', 'closed']);

export function filterFromParam(value: string | null): InboxFilter {
  if (value === 'needs_human') return 'needs_you';
  if (value && FILTER_KEYS.has(value as InboxFilter)) return value as InboxFilter;
  return 'all';
}

function readLocationParam(name: string): string | null {
  if (typeof window === 'undefined') return null;
  return new URLSearchParams(window.location.search).get(name);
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

function replyError(error: unknown): string {
  const status = error instanceof ApiError ? error.status : 0;
  if (status === 409) return 'The conversation changed elsewhere. It was reloaded; try again.';
  if (status === 422) return 'Write a message first (up to 4,000 characters).';
  if (status === 503) return 'The inbox is unavailable right now. Try again shortly.';
  return "The reply couldn't be sent. Check your connection and try again.";
}

export type InboxWorkspaceContextValue = {
  active: boolean;
  authReady: boolean;
  identity: AuthIdentity | null;
  actor: TeamActor | null;
  teamPending: boolean;
  teamError: boolean;
  owner: boolean;
  capability: UseQueryResult<Capabilities, Error>;
  status: UseQueryResult<AccessStatus, Error>;
  conversations: UseQueryResult<ListResponse, Error>;
  messages: UseQueryResult<MessagesResponse, Error>;
  ready: boolean;
  consentMissing: boolean;
  whatsappBound: boolean;
  items: InboxConversation[];
  visible: InboxConversation[];
  counts: Record<InboxFilter, number>;
  channelStatuses: ChannelStatus[];
  channels: InboxChannel[];
  selectedId: string | null;
  selected: InboxConversation | null;
  filter: InboxFilter;
  channel: InboxChannel | 'all';
  query: string;
  setFilter: (value: InboxFilter) => void;
  setChannel: (value: InboxChannel | 'all') => void;
  setQuery: (value: string) => void;
  select: (id: string | null) => void;
  notice: string;
  drafts: Record<string, string>;
  setDraft: (id: string, text: string) => void;
  consentOpen: boolean;
  setConsentOpen: (open: boolean) => void;
  tenantId: string | null;
  businessHours: string | null;
  refreshConsent: () => void;
  transition: UseMutationResult<InboxConversation, Error, 'take_over' | 'return_to_ai' | 'close'>;
  assign: UseMutationResult<InboxConversation, Error, void>;
  send: UseMutationResult<{ message_id: string; status: string }, Error, string>;
  focusThread: () => void;
  focusList: () => void;
};

const InboxWorkspaceContext = createContext<InboxWorkspaceContextValue | null>(null);

export function useInboxWorkspaceOptional(): InboxWorkspaceContextValue | null {
  return useContext(InboxWorkspaceContext);
}

export function useInboxWorkspace(): InboxWorkspaceContextValue {
  const value = useContext(InboxWorkspaceContext);
  if (!value) {
    throw new Error('useInboxWorkspace must be used inside InboxWorkspaceProvider');
  }
  return value;
}

/**
 * Shared Inbox state for Panel 2 (queue) and Panel 3 (thread workspace).
 *
 * `active` gates every API query so mounting the provider in the console shell
 * does not poll Inbox endpoints while the operator is on another route.
 */
export function InboxWorkspaceProvider({ active, children }: { active: boolean; children: ReactNode }) {
  const [authReady, setAuthReady] = useState(false);
  const [identity, setIdentity] = useState<AuthIdentity | null>(null);

  useEffect(() => {
    let mounted = true;
    let changes = 0;
    const auth = getSupabase().auth;
    const apply = (session: { user?: { id?: string }; access_token?: string } | null) => {
      if (!mounted) return;
      const userId = session?.user?.id;
      const accessToken = session?.access_token;
      setIdentity(userId && accessToken ? { userId, accessToken } : null);
      setAuthReady(true);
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
      mounted = false;
      data.subscription.unsubscribe();
    };
  }, []);

  return (
    <InboxWorkspaceState
      key={identity?.userId ?? 'anonymous'}
      active={active}
      authReady={authReady}
      identity={identity}
    >
      {children}
    </InboxWorkspaceState>
  );
}

function InboxWorkspaceState({
  active,
  authReady,
  identity,
  children,
}: {
  active: boolean;
  authReady: boolean;
  identity: AuthIdentity | null;
  children: ReactNode;
}) {
  const userId = identity?.userId ?? '';
  const auth: AuthHeader | null = identity ? { Authorization: `Bearer ${identity.accessToken}` } : null;
  const client = useQueryClient();
  const business = useBusinessSettings().data;
  const [selectedId, setSelectedId] = useState<string | null>(() => readLocationParam('c'));
  const [filter, setFilter] = useState<InboxFilter>(() => filterFromParam(readLocationParam('filter')));
  const [channel, setChannel] = useState<InboxChannel | 'all'>('all');
  const [query, setQuery] = useState('');
  const [notice, setNotice] = useState('');
  const [consentOpen, setConsentOpen] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const team = useQuery({
    queryKey: ['team-self'],
    queryFn: fetchTeamSelf,
    retry: false,
    enabled: active,
  });
  const actor = team.data?.actor ?? null;
  const owner = actor?.role === 'owner';
  const hasActor = Boolean(actor);

  const capability = useQuery({
    queryKey: ['inbox-capabilities', userId],
    queryFn: () => {
      if (!auth) throw new Error('Not signed in');
      return apiFetch<Capabilities>('/api/inbox/capabilities', { headers: auth });
    },
    enabled: active && Boolean(identity) && hasActor,
    retry: false,
    refetchInterval: 15000,
  });
  const ready = capability.data?.ready === true;
  const status = useQuery({
    queryKey: ['inbox-access-status', userId],
    queryFn: () => {
      if (!auth) throw new Error('Not signed in');
      return apiFetch<AccessStatus>('/api/inbox/status', { headers: auth });
    },
    enabled: active && Boolean(identity) && hasActor && owner,
    retry: false,
    refetchInterval: 30000,
  });
  const conversations = useQuery({
    queryKey: ['inbox-conversations', userId],
    queryFn: async () => {
      if (!auth) throw new Error('Not signed in');
      const value = await apiFetch<unknown>('/api/inbox/conversations', { headers: auth });
      if (!validList(value)) throw new Error('Invalid conversation list');
      return value;
    },
    enabled: active && Boolean(identity) && hasActor && ready,
    retry: false,
    refetchInterval: 8000,
  });
  const items = useMemo<InboxConversation[]>(() => conversations.data?.items ?? [], [conversations.data?.items]);
  const selected = items.find((item) => item.conversation_id === selectedId) ?? null;
  const selectedChannel = selected?.channel;
  const messages = useQuery({
    queryKey: ['inbox-messages', userId, selectedId, selectedChannel],
    queryFn: async () => {
      if (!auth) throw new Error('Not signed in');
      const value = await apiFetch<unknown>('/api/inbox/messages', {
        headers: auth,
        params: { conversation_id: selectedId ?? undefined, channel: selectedChannel },
      });
      if (!validMessages(value)) throw new Error('Invalid message history');
      return value;
    },
    enabled: active && Boolean(identity) && hasActor && ready && Boolean(selected),
    retry: false,
    refetchInterval: 8000,
  });

  const channelStatuses = useMemo<ChannelStatus[]>(
    () => capability.data?.channel_statuses ?? conversations.data?.channels ?? [],
    [capability.data?.channel_statuses, conversations.data?.channels],
  );
  const channelsInUse = useMemo(() => {
    const seen = new Set<InboxChannel>();
    for (const item of items) seen.add(item.channel);
    return [...seen];
  }, [items]);
  const channels = useMemo(() => {
    const seen = new Set<InboxChannel>();
    for (const row of channelStatuses) seen.add(row.channel);
    for (const item of channelsInUse) seen.add(item);
    return seen.size ? [...seen] : (['webchat', 'whatsapp'] as InboxChannel[]);
  }, [channelsInUse, channelStatuses]);
  const visible = useMemo(
    () => visibleConversations(items, filter, channel, query, userId || null),
    [items, filter, channel, query, userId],
  );
  const counts = useMemo(() => {
    const base = items.filter((item) => matchesChannel(item, channel) && matchesSearch(item, query));
    return {
      all: base.length,
      needs_you: base.filter((item) => item.state === 'needs_human').length,
      mine: base.filter((item) => item.assignee?.id === userId).length,
      ai_handling: base.filter((item) => item.state === 'ai_handling').length,
      closed: base.filter((item) => item.state === 'closed').length,
    } satisfies Record<InboxFilter, number>;
  }, [items, channel, query, userId]);

  const select = useCallback(
    (id: string | null) => {
      setNotice('');
      setSelectedId(id);
      if (typeof window === 'undefined') return;
      const params = new URLSearchParams();
      if (id) params.set('c', id);
      if (filter !== 'all') params.set('filter', filter);
      const qs = params.toString();
      window.history.replaceState(null, '', qs ? `/inbox?${qs}` : '/inbox');
    },
    [filter],
  );

  const patchConversation = useCallback(
    (updated: InboxConversation) => {
      client.setQueryData<ListResponse>(['inbox-conversations', userId], (old) =>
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
    },
    [client, userId],
  );

  const transition = useMutation<InboxConversation, Error, 'take_over' | 'return_to_ai' | 'close'>({
    mutationFn: async (target) => {
      if (!selected) throw new Error('No conversation selected');
      if (!auth) throw new Error('Not signed in');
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
      void client.invalidateQueries({ queryKey: ['inbox-conversations', userId] });
    },
    onError: (error) => {
      setNotice(
        error instanceof ApiError && error.status === 409
          ? 'Someone else changed this conversation. The list was reloaded.'
          : "The conversation state couldn't be saved.",
      );
      void client.invalidateQueries({ queryKey: ['inbox-conversations', userId] });
    },
  });

  const assign = useMutation<InboxConversation, Error, void>({
    mutationFn: async () => {
      if (!selected) throw new Error('No conversation selected');
      if (!auth) throw new Error('Not signed in');
      const result = await apiFetch<InboxConversation>('/api/inbox/assign', {
        method: 'POST',
        headers: auth,
        body: JSON.stringify({
          conversation_id: selected.conversation_id,
          channel: selected.channel,
          staff_id: userId,
          expected_generation: selected.generation,
        }),
      });
      if (!result?.conversation_id || result.state !== 'human') throw new Error('Unconfirmed assignment');
      return result;
    },
    onSuccess: (result) => {
      patchConversation(result);
      setNotice(`Assigned to ${result.assignee?.name ?? 'you'}.`);
      void client.invalidateQueries({ queryKey: ['inbox-conversations', userId] });
    },
    onError: () => setNotice("The assignment couldn't be saved."),
  });

  const send = useMutation<{ message_id: string; status: string }, Error, string>({
    mutationFn: async (text) => {
      if (!selected || selected.state !== 'human') throw new Error('Take over first');
      if (!auth) throw new Error('Not signed in');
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
      void client.invalidateQueries({ queryKey: ['inbox-messages', userId] });
      void client.invalidateQueries({ queryKey: ['inbox-conversations', userId] });
      void messages.refetch();
    },
    onError: (error) => setNotice(replyError(error)),
  });

  const focusThread = useCallback(() => {
    if (typeof document === 'undefined') return;
    document.getElementById('inbox-thread-pane')?.focus();
  }, []);

  const focusList = useCallback(() => {
    if (typeof document === 'undefined') return;
    if (selectedId) {
      const rows = Array.from(document.querySelectorAll<HTMLElement>(`[data-testid="inbox-row-${selectedId}"]`));
      const visibleRow = rows.find((row) => row.getClientRects().length > 0);
      if (visibleRow) {
        visibleRow.focus();
        return;
      }
    }
    const lists = Array.from(document.querySelectorAll<HTMLElement>('[data-inbox-listbox="true"]'));
    lists.find((list) => list.getClientRects().length > 0)?.focus();
  }, [selectedId]);

  const setDraft = useCallback((id: string, text: string) => {
    setDrafts((current) => ({ ...current, [id]: text }));
  }, []);

  const refreshConsent = useCallback(() => {
    void client.invalidateQueries({ queryKey: ['inbox-capabilities', userId] });
    void client.invalidateQueries({ queryKey: ['inbox-access-status', userId] });
    void client.invalidateQueries({ queryKey: ['inbox-conversations', userId] });
  }, [client, userId]);

  const consentMissing =
    owner && status.data?.entitled === true && status.data?.consent_accepted === false;
  const whatsappBound = (
    capability.data?.bound_channels ??
    channelStatuses.filter((row) => row.ready).map((row) => row.channel)
  ).includes('whatsapp');

  const value = useMemo<InboxWorkspaceContextValue>(
    () => ({
      active,
      authReady,
      identity,
      actor,
      teamPending: team.isPending,
      teamError: team.isError,
      owner,
      capability,
      status,
      conversations,
      messages,
      ready,
      consentMissing,
      whatsappBound,
      items,
      visible,
      counts,
      channelStatuses,
      channels,
      selectedId,
      selected,
      filter,
      channel,
      query,
      setFilter,
      setChannel,
      setQuery,
      select,
      notice,
      drafts,
      setDraft,
      consentOpen,
      setConsentOpen,
      tenantId: business?.tenant_id ?? null,
      businessHours: business?.business_hours ?? null,
      refreshConsent,
      transition,
      assign,
      send,
      focusThread,
      focusList,
    }),
    [
      active,
      authReady,
      identity,
      actor,
      team.isPending,
      team.isError,
      owner,
      capability,
      status,
      conversations,
      messages,
      ready,
      consentMissing,
      whatsappBound,
      items,
      visible,
      counts,
      channelStatuses,
      channels,
      selectedId,
      selected,
      filter,
      channel,
      query,
      select,
      notice,
      drafts,
      setDraft,
      consentOpen,
      business?.tenant_id,
      business?.business_hours,
      refreshConsent,
      transition,
      assign,
      send,
      focusThread,
      focusList,
    ],
  );

  return <InboxWorkspaceContext.Provider value={value}>{children}</InboxWorkspaceContext.Provider>;
}

