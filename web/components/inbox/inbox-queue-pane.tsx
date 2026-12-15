'use client';

import { useRef } from 'react';
import { MessageSquare, Search } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { StatusBadge } from '@/components/vn/status-badge';
import {
  FILTERS,
  channelLabel,
  channelShort,
  contactLabel,
  initialsOf,
  leadTagAriaLabel,
  leadTagLabel,
  leadTagTone,
  nextIndex,
  ownerInitials,
  ownerLabel,
  stateAriaLabel,
  stateLabel,
  stateTone,
  waitingLabel,
  type InboxConversation,
} from '@/lib/inbox-view';
import { cn } from '@/lib/utils';
import {
  InboxWorkspaceProvider,
  useInboxWorkspace,
  useInboxWorkspaceOptional,
} from './inbox-workspace-store';

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2';

/**
 * Panel 2 queue for /inbox: search, status filters, channel filters, and the
 * scrollable conversation list. Reads the shared InboxWorkspaceProvider so the
 * Panel 3 thread in /inbox stays selected and live as rows are clicked.
 */
export function InboxQueuePane() {
  const context = useInboxWorkspaceOptional();
  if (!context) {
    return (
      <InboxWorkspaceProvider active>
        <InboxQueuePaneConnected />
      </InboxWorkspaceProvider>
    );
  }
  return <InboxQueuePaneConnected />;
}

function InboxQueuePaneConnected() {
  const ctx = useInboxWorkspace();
  const listRef = useRef<HTMLDivElement | null>(null);
  const rowRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const moveInList = (delta: number) => {
    if (!ctx.visible.length) return;
    const current = ctx.visible.findIndex((item) => item.conversation_id === ctx.selectedId);
    const index = nextIndex(current, ctx.visible.length, delta);
    if (index >= 0) {
      const next = ctx.visible[index];
      ctx.select(next.conversation_id);
      rowRefs.current[next.conversation_id]?.focus();
    }
  };
  const filtered = ctx.query.trim() !== '' || ctx.filter !== 'all' || ctx.channel !== 'all';
  const busy = !ctx.authReady || ctx.teamPending || (Boolean(ctx.actor) && ctx.capability.isPending);
  const countLabel = filtered
    ? `${ctx.visible.length} matching conversations`
    : `${ctx.visible.length} conversations`;

  return (
    <div className="flex h-full min-h-0 w-full flex-col bg-card" data-testid="inbox-queue-pane">
      <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-border px-3">
        <div className="flex min-w-0 items-center gap-2">
          <h2 className="truncate text-[13px] font-semibold tracking-[-0.01em]">Inbox</h2>
          <Badge
            variant="secondary"
            className="rounded-full px-2 py-0 text-xs font-medium tabular-nums"
            aria-label={countLabel}
            data-testid="inbox-queue-count"
          >
            {ctx.visible.length}
          </Badge>
        </div>
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
          {ctx.visible.length === 1 ? '1 thread' : `${ctx.visible.length} threads`}
        </span>
      </div>

      <div className="shrink-0 space-y-2 border-b border-border p-3">
        <div className="search-input !max-w-none w-full">
          <Search size={14} aria-hidden />
          <input
            type="search"
            aria-label="Search conversations"
            placeholder="Search contact or message"
            value={ctx.query}
            onChange={(event) => ctx.setQuery(event.target.value)}
            className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
          />
        </div>
        <div className="inbox-ai-filters" role="group" aria-label="Filter conversations">
          {FILTERS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              className="inbox-ai-chip focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 active:opacity-90"
              aria-pressed={ctx.filter === tab.key}
              data-active={ctx.filter === tab.key ? 'true' : 'false'}
              onClick={() => ctx.setFilter(tab.key)}
              data-testid={`inbox-filter-${tab.key}`}
            >
              {tab.label}
              <span className="vn-tnum tabular-nums">{ctx.counts[tab.key]}</span>
            </button>
          ))}
        </div>
        <div className="inbox-ai-channels" role="group" aria-label="Filter by channel">
          <button
            type="button"
            className={cn('inbox-ai-channel', FOCUS_RING)}
            aria-pressed={ctx.channel === 'all'}
            data-active={ctx.channel === 'all' ? 'true' : 'false'}
            onClick={() => ctx.setChannel('all')}
            data-testid="inbox-channel-all"
          >
            All channels
          </button>
          {ctx.channels.map((value) => (
            <button
              key={value}
              type="button"
              className={cn('inbox-ai-channel', FOCUS_RING)}
              aria-pressed={ctx.channel === value}
              data-active={ctx.channel === value ? 'true' : 'false'}
              onClick={() => ctx.setChannel(value)}
              data-testid={`inbox-channel-${value}`}
            >
              <span aria-hidden>{channelShort(value)}</span>
              {channelLabel(value)}
            </button>
          ))}
        </div>
      </div>

      <div
        ref={listRef}
        className="inbox-ai-rows flex-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        data-inbox-listbox="true"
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
            ctx.focusThread();
          }
        }}
      >
        {!ctx.authReady ? (
          <ListSkeleton />
        ) : !ctx.identity ? (
          <p role="status" className="p-4 text-sm text-muted-foreground">
            Sign in to view the inbox.
          </p>
        ) : ctx.teamPending ? (
          <ListSkeleton />
        ) : ctx.teamError || !ctx.actor ? (
          <p role="status" className="p-4 text-sm text-muted-foreground">
            The inbox isn&apos;t available for this account.
          </p>
        ) : ctx.capability.isPending ? (
          <ListSkeleton />
        ) : ctx.capability.isError ? (
          <div className="p-3 text-sm" role="alert">
            <p>The conversation list couldn&apos;t be loaded.</p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className={cn('mt-2 min-h-11', FOCUS_RING)}
              onClick={() => ctx.capability.refetch()}
            >
              Try again
            </Button>
          </div>
        ) : !ctx.ready ? (
          <div className="inbox-ai-empty-list">
            <MessageSquare className="mx-auto size-5" aria-hidden />
            <p>Connect web chat or WhatsApp to receive the first conversation.</p>
          </div>
        ) : ctx.conversations.isPending ? (
          <ListSkeleton />
        ) : ctx.conversations.isError ? (
          <div className="p-3 text-sm" role="alert">
            <p>The conversation list couldn&apos;t be loaded.</p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className={cn('mt-2 min-h-11', FOCUS_RING)}
              onClick={() => ctx.conversations.refetch()}
            >
              Try again
            </Button>
          </div>
        ) : ctx.visible.length === 0 ? (
          <div className="inbox-ai-empty-list">
            <MessageSquare className="mx-auto size-5" aria-hidden />
            <p>
              {ctx.items.length === 0
                ? 'No conversations yet. New messages from any connected channel appear here.'
                : 'No conversations match this view.'}
            </p>
            {(ctx.query || ctx.filter !== 'all' || ctx.channel !== 'all') && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className={FOCUS_RING}
                onClick={() => {
                  ctx.setQuery('');
                  ctx.setFilter('all');
                  ctx.setChannel('all');
                }}
              >
                Clear search and filters
              </Button>
            )}
          </div>
        ) : (
          ctx.visible.map((item) => (
            <ConversationRow
              key={`${item.channel}:${item.conversation_id}`}
              conversation={item}
              active={ctx.selectedId === item.conversation_id}
              buttonRef={(node) => {
                rowRefs.current[item.conversation_id] = node;
              }}
              onSelect={() => ctx.select(item.conversation_id)}
              onOpenThread={ctx.focusThread}
            />
          ))
        )}
      </div>
      {ctx.conversations.data?.complete === false && (
        <p className="inbox-ai-partial">
          Showing the {ctx.items.length} most recent conversations.
        </p>
      )}
      {busy ? <span className="sr-only" role="status">Loading conversations…</span> : null}
    </div>
  );
}

function ListSkeleton() {
  return (
    <div className="space-y-2 p-3" aria-hidden>
      <span className="skeleton skeleton--row block" />
      <span className="skeleton skeleton--row block" />
      <span className="skeleton skeleton--row block" />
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
      className={cn('inbox-ai-row', FOCUS_RING)}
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
