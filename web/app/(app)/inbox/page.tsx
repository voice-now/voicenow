'use client';

import { Fragment, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import Link from 'next/link';
import {
  ArrowLeft,
  Check,
  PanelRight,
  RefreshCw,
  UserRound,
  X,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { StatusBadge } from '@/components/vn/status-badge';
import { ConsoleEmptyIllustration } from '@/components/vn/console-state';
import { ConsentDialog } from '@/components/consent/consent-dialog';
import { useFmt } from '@/lib/i18n/use-fmt';
import {
  channelLabel,
  channelShort,
  contactLabel,
  handoffCategoryLabel,
  initialsOf,
  leadTagAriaLabel,
  leadTagLabel,
  leadTagTone,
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
  type ChannelStatus,
  type MessagesResponse,
} from '@/components/inbox/inbox-workspace-store';
import { InboxQueuePane } from '@/components/inbox/inbox-queue-pane';

const FOCUS_RING = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2';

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

function subscribeNarrow(callback: () => void) {
  const mq = window.matchMedia('(max-width: 900px)');
  mq.addEventListener('change', callback);
  return () => mq.removeEventListener('change', callback);
}

function narrowSnapshot() {
  return window.matchMedia('(max-width: 900px)').matches;
}

function narrowServerSnapshot() {
  return false;
}

export default function InboxPage() {
  const context = useInboxWorkspaceOptional();
  if (!context) {
    return (
      <InboxWorkspaceProvider active>
        <InboxPageWorkspace />
      </InboxWorkspaceProvider>
    );
  }
  return <InboxPageWorkspace />;
}

function InboxPageWorkspace() {
  const ctx = useInboxWorkspace();
  const fmt = useFmt();
  const narrow = useSyncExternalStore(subscribeNarrow, narrowSnapshot, narrowServerSnapshot);
  const [detailsOpen, setDetailsOpen] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia('(min-width: 1280px)').matches : false,
  );
  const selected = ctx.selected;

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      {ctx.consentMissing && ctx.whatsappBound && (
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-warning-solid/30 bg-warning-soft px-5 py-3 text-sm">
          <p>
            <strong className="font-medium">WhatsApp AI Inbox consent is not recorded.</strong>{' '}
            WhatsApp messages wait for a teammate until you accept the current notice. Web chat keeps working.
          </p>
          <Button size="sm" className="min-h-11" onClick={() => ctx.setConsentOpen(true)}>
            Review consent
          </Button>
        </div>
      )}

      <div className="flex min-h-0 flex-1">
        {narrow && !selected && (
          <div
            className="flex min-h-0 flex-1 flex-col min-[901px]:hidden max-[900px]:min-h-[560px]"
            data-testid="inbox-mobile-queue"
          >
            <InboxQueuePane />
          </div>
        )}

        <section
          className={cn(
            'flex min-h-0 min-w-0 flex-1',
            selected ? 'flex' : 'hidden min-[901px]:flex',
          )}
          data-testid="inbox-ai-workspace"
          aria-label="Conversation workspace"
        >
          <div
            className="flex min-h-0 w-full flex-1"
            data-has-selection={selected ? 'true' : 'false'}
            data-mobile={selected ? 'thread' : 'list'}
          >
            <section
              id="inbox-thread-pane"
              className="inbox-ai-pane inbox-ai-thread !flex min-h-0 min-w-0 flex-1 flex-col max-[900px]:min-h-[560px]"
              aria-label={selected ? `Conversation with ${contactLabel(selected)}` : 'Conversation'}
              tabIndex={-1}
              onKeyDown={(event) => {
                if (event.key === 'ArrowLeft') {
                  event.preventDefault();
                  ctx.focusList();
                }
              }}
            >
              {selected ? (
                <>
                  <ThreadHeader
                    conversation={selected}
                    isMe={selected.assignee?.id === ctx.identity?.userId}
                    busy={ctx.transition.isPending || ctx.assign.isPending}
                    fmt={fmt}
                    detailsOpen={detailsOpen}
                    onToggleDetails={() => setDetailsOpen((open) => !open)}
                    onBack={() => ctx.select(null)}
                    onTakeOver={() => ctx.transition.mutate('take_over')}
                    onReturnToAi={() => ctx.transition.mutate('return_to_ai')}
                    onClose={() => ctx.transition.mutate('close')}
                    onAssign={() => ctx.assign.mutate()}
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
                  {ctx.notice && (
                    <p role="status" className="inbox-ai-notice">
                      {ctx.notice}
                    </p>
                  )}
                  <ThreadMessages
                    conversation={selected}
                    messages={ctx.messages}
                    fmt={fmt}
                  />
                  <Composer
                    conversation={selected}
                    draft={ctx.drafts[selected.conversation_id] ?? ''}
                    onDraft={(text) => ctx.setDraft(selected.conversation_id, text)}
                    sending={ctx.send.isPending}
                    onTakeOver={() => ctx.transition.mutate('take_over')}
                    onSend={(text) => ctx.send.mutate(text)}
                  />
                </>
              ) : (
                <InboxEmptyWorkspace />
              )}
            </section>

            {selected && detailsOpen && (
              <aside
                id="inbox-conversation-details"
                className="inbox-ai-pane inbox-ai-context hidden min-h-0 shrink-0 min-[901px]:!flex min-[901px]:w-[280px] xl:w-[300px]"
                aria-label="Conversation details"
              >
                <ConversationContext
                  conversation={selected}
                  messages={ctx.messages.data}
                  businessHours={ctx.businessHours}
                  channelStatuses={ctx.channelStatuses}
                  fmt={fmt}
                />
              </aside>
            )}
          </div>
        </section>
      </div>

      <ConsentDialog
        open={ctx.consentOpen}
        onOpenChange={ctx.setConsentOpen}
        tenantId={ctx.tenantId}
        onAccepted={ctx.refreshConsent}
      />
    </div>
  );
}

function InboxEmptyWorkspace() {
  const ctx = useInboxWorkspace();
  const loading = !ctx.authReady || ctx.teamPending || (ctx.identity && ctx.actor && ctx.capability.isPending);

  if (loading) {
    return (
      <div className="inbox-ai-thread-placeholder" role="status">
        <p className="text-sm text-muted-foreground">Loading inbox…</p>
      </div>
    );
  }
  if (!ctx.identity || ctx.teamError || !ctx.actor) {
    return (
      <p role="status" className="p-4 text-sm text-muted-foreground sm:p-5">
        The inbox isn&apos;t available for this account.
      </p>
    );
  }
  if (ctx.capability.isError) {
    return (
      <div role="alert" className="m-4 rounded-xl border border-border bg-card p-6 sm:m-5">
        <p role="alert">The inbox couldn&apos;t be loaded.</p>
        <Button
          variant="outline"
          className={cn('mt-3 min-h-11', FOCUS_RING)}
          onClick={() => ctx.capability.refetch()}
        >
          <RefreshCw aria-hidden /> Try again
        </Button>
      </div>
    );
  }

  const missingChannels = ctx.channelStatuses.some((row) => !row.ready);

  if (!ctx.ready) {
    return (
      <div className="inbox-ai-thread-placeholder inbox-ai-thread-placeholder--ready" role="status">
        <ConsoleEmptyIllustration kind="empty" className="h-[120px] w-auto sm:h-[136px] sm:w-auto" />
        <div className="max-w-md space-y-1.5">
          <h2 className="inbox-ai-placeholder-title">No channel is connected yet</h2>
          <p className="inbox-ai-placeholder-body">
            The inbox shows conversations from every connected channel. Connect web chat or WhatsApp to receive the
            first one.
          </p>
        </div>
        {ctx.channelStatuses.length > 0 && (
          <div className="inbox-ai-readiness" aria-label="Channel readiness">
            {ctx.channelStatuses.map((row) => (
              <Badge
                key={row.channel}
                variant={row.ready ? 'qualified' : 'secondary'}
                className="rounded-full font-medium"
                data-testid={`inbox-readiness-${row.channel}`}
              >
                {row.label}
                <span className="ml-1 font-normal">{row.ready ? 'Ready' : 'Not connected'}</span>
              </Badge>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-center gap-2">
          <Button variant="outline" className={cn('min-h-11', FOCUS_RING)} onClick={() => ctx.capability.refetch()}>
            <RefreshCw aria-hidden /> Try again
          </Button>
          {ctx.owner && (
            <Button asChild className={cn('min-h-11', FOCUS_RING)}>
              <Link href="/connect">Connect a channel</Link>
            </Button>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="inbox-ai-thread-placeholder inbox-ai-thread-placeholder--ready" role="status">
      <ConsoleEmptyIllustration kind="empty" className="h-[120px] w-auto sm:h-[136px] sm:w-auto" />
      <div className="max-w-md space-y-1.5">
        <h2 className="inbox-ai-placeholder-title">
          {ctx.items.length === 0 ? 'Inbox ready for conversations' : 'Select a conversation to read it and reply.'}
        </h2>
        <p className="inbox-ai-placeholder-body">
          {ctx.items.length === 0
            ? 'When customers message a connected channel, the conversation appears here. The AI answers until a teammate takes over.'
            : 'Pick a thread from the queue to see messages, take over from the AI, or reply as your team.'}
        </p>
      </div>
      {ctx.channelStatuses.length > 0 && (
        <div className="inbox-ai-readiness" aria-label="Channel readiness">
          {ctx.channelStatuses.map((row) => (
            <Badge
              key={row.channel}
              variant={row.ready ? 'qualified' : 'secondary'}
              className="rounded-full font-medium"
              data-testid={`inbox-readiness-${row.channel}`}
            >
              {row.label}
              <span className="ml-1 font-normal">{row.ready ? 'Ready' : 'Not connected'}</span>
            </Badge>
          ))}
        </div>
      )}
      {ctx.owner && missingChannels && (
        <Button asChild variant="outline" size="sm" className={cn('min-h-11', FOCUS_RING)}>
          <Link href="/connect">Connect a channel</Link>
        </Button>
      )}
      {!ctx.owner && missingChannels && (
        <p className="text-xs">Ask a workspace owner to connect a channel.</p>
      )}
      {ctx.items.length > 0 && (
        <p className="text-xs">Keyboard: ↑ ↓ to move, → to open the thread, ← to return to the list.</p>
      )}
    </div>
  );
}

function ThreadHeader({
  conversation,
  isMe,
  busy,
  fmt,
  detailsOpen,
  onToggleDetails,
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
  detailsOpen: boolean;
  onToggleDetails: () => void;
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
      <div className="inbox-ai-thread-actions" role="group" aria-label="Conversation actions">
        <Button
          type="button"
          size="sm"
          variant="outline"
          className={cn('hidden min-h-11 min-[901px]:inline-flex', FOCUS_RING)}
          aria-expanded={detailsOpen}
          aria-controls="inbox-conversation-details"
          onClick={onToggleDetails}
          data-testid="inbox-details-toggle"
        >
          <PanelRight aria-hidden /> Details
        </Button>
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
  messages: ReturnType<typeof useInboxWorkspace>['messages'];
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
          <Button variant="outline" className={cn('mt-2 min-h-11', FOCUS_RING)} onClick={() => messages.refetch()}>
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
                  <p className="whitespace-pre-wrap break-words leading-snug">{message.content || '(empty message)'}</p>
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
          className="inbox-ai-textarea focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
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
          <dd>{conversation.last_message_at ? fmt.dateTime(conversation.last_message_at) : 'Not recorded'}</dd>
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
          <Link
            href={`/reservations?ticket=${ticket}`}
            className={cn('text-sm font-medium underline active:opacity-80', FOCUS_RING)}
          >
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
