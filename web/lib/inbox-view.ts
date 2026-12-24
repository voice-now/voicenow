/** Pure view model for the AI-first Inbox.
 *
 * Keeping the filter/search/owner/waiting rules here lets the page stay a thin
 * renderer and lets `node --test` pin the behaviour without a browser.
 */

export type InboxState = 'ai_handling' | 'needs_human' | 'human' | 'closed';
export type InboxChannel = 'webchat' | 'whatsapp' | 'messenger' | 'instagram' | 'tiktok';
export type InboxFilter = 'all' | 'needs_you' | 'mine' | 'ai_handling' | 'closed';
/** Sales Lite qualification tag; `qualified` is set by a human, never guessed. */
export type InboxLeadTag = 'hot' | 'warm' | 'not_interested' | 'qualified';
export type LeadTagTone = 'hot' | 'warm' | 'neutral' | 'qualified';

export type InboxAssignee = { id: string; name: string; initials: string; role?: string };

export type InboxConversation = {
  conversation_id: string;
  channel: InboxChannel;
  mode: 'ai' | 'human';
  state: InboxState;
  generation: number;
  title: string;
  key_kind?: 'number' | 'name' | null;
  assignee: InboxAssignee | null;
  handoff_reason: string | null;
  handoff_category: 'out_of_scope' | 'usage_limit' | 'customer_asked' | 'error' | null;
  waiting_since: string | null;
  lead_tag?: InboxLeadTag | null;
  lead_context?: Record<string, unknown> | null;
  ai_disabled?: boolean;
  opt_out?: boolean;
  ambiguous?: boolean;
  last_message?: string | null;
  last_message_at?: string | null;
  last_sender?: 'customer' | 'ai' | 'human' | 'system' | null;
  updated_at?: string | null;
};

export type InboxMessage = {
  message_id: string;
  content: string;
  created_at: string;
  direction: 'incoming' | 'outgoing';
  sender?: 'customer' | 'ai' | 'human' | 'system' | string;
  kind?: string;
  dispatch_status?: string | null;
  provider_receipt?: string | null;
  provider_error?: string | null;
};

/** Provider errors are already sanitized by the backend; keep the bubble bounded too. */
export const MAX_PROVIDER_ERROR_DISPLAY = 240;

export function providerErrorForDisplay(value: string | null | undefined): string | null {
  if (!value) return null;
  const text = String(value).replace(/\s+/g, ' ').trim();
  if (!text) return null;
  return text.length <= MAX_PROVIDER_ERROR_DISPLAY
    ? text
    : `${text.slice(0, MAX_PROVIDER_ERROR_DISPLAY - 1)}…`;
}

export const FILTERS: { key: InboxFilter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'needs_you', label: 'Needs you' },
  { key: 'mine', label: 'Mine' },
  { key: 'ai_handling', label: 'AI handling' },
  { key: 'closed', label: 'Closed' },
];

const STATE_LABELS: Record<InboxState, string> = {
  ai_handling: 'AI handling',
  needs_human: 'Needs a human',
  human: 'Human handling',
  closed: 'Closed',
};

export type BadgeTone = 'green' | 'amber' | 'blue' | 'gray';

const STATE_TONES: Record<InboxState, BadgeTone> = {
  ai_handling: 'green',
  needs_human: 'amber',
  human: 'blue',
  closed: 'gray',
};

const LEAD_TAG_LABELS: Record<InboxLeadTag, string> = {
  hot: 'Hot',
  warm: 'Warm',
  not_interested: 'Not Interested',
  qualified: 'Qualified',
};

const LEAD_TAG_TONES: Record<InboxLeadTag, LeadTagTone> = {
  hot: 'hot',
  warm: 'warm',
  not_interested: 'neutral',
  qualified: 'qualified',
};

const CHANNEL_LABELS: Record<InboxChannel, string> = {
  webchat: 'Web chat',
  whatsapp: 'WhatsApp',
  messenger: 'Messenger',
  instagram: 'Instagram',
  tiktok: 'TikTok',
};

const HANDOFF_LABELS: Record<string, string> = {
  out_of_scope: 'Out of scope',
  usage_limit: 'Usage limit reached',
  customer_asked: 'Customer asked for a person',
  error: 'Agent error',
};

export function stateLabel(state: InboxState): string {
  return STATE_LABELS[state] ?? 'AI handling';
}

export function stateTone(state: InboxState): BadgeTone {
  return STATE_TONES[state] ?? 'gray';
}

export function stateAriaLabel(state: InboxState): string {
  return `Conversation status: ${stateLabel(state)}`;
}

/** Readable label for a lead tag; unknown/absent values render no badge. */
export function leadTagLabel(tag: string | null | undefined): string | null {
  if (!tag || !(tag in LEAD_TAG_LABELS)) return null;
  return LEAD_TAG_LABELS[tag as InboxLeadTag];
}

export function leadTagTone(tag: string | null | undefined): LeadTagTone | null {
  if (!tag || !(tag in LEAD_TAG_TONES)) return null;
  return LEAD_TAG_TONES[tag as InboxLeadTag];
}

export function leadTagAriaLabel(tag: string | null | undefined): string {
  return `Lead status: ${leadTagLabel(tag) ?? 'not classified'}`;
}

/** Tag filter used by the queue chips and the API `lead_tag` query. */
export function matchesLeadTag(
  conversation: InboxConversation,
  tag: InboxLeadTag | 'all',
): boolean {
  return tag === 'all' || conversation.lead_tag === tag;
}

export function channelLabel(channel: InboxChannel): string {
  return CHANNEL_LABELS[channel] ?? channel;
}

export function channelShort(channel: InboxChannel): string {
  switch (channel) {
    case 'whatsapp':
      return 'WA';
    case 'webchat':
      return 'Web';
    case 'messenger':
      return 'Msg';
    case 'instagram':
      return 'IG';
    case 'tiktok':
      return 'TT';
    default:
      return '?';
  }
}

export function handoffCategoryLabel(category: string | null | undefined): string {
  if (!category) return HANDOFF_LABELS.error;
  return HANDOFF_LABELS[category] ?? HANDOFF_LABELS.error;
}

export function initialsOf(value: string): string {
  const words = String(value || '')
    .replace(/@/g, ' ')
    .split(/\s+/)
    .filter(Boolean);
  if (!words.length) return '?';
  return words
    .slice(0, 2)
    .map((word) => Array.from(word)[0] ?? '')
    .join('')
    .toUpperCase();
}

/** Who owns the conversation, in one line. AI is never shown as a person. */
export function ownerLabel(conversation: InboxConversation): string {
  if (conversation.state === 'ai_handling') return 'AI';
  if (conversation.assignee) return conversation.assignee.name || conversation.assignee.initials;
  if (conversation.state === 'needs_human') return 'Unassigned';
  if (conversation.state === 'closed') return 'Closed';
  return 'Unassigned';
}

export function ownerInitials(conversation: InboxConversation): string {
  if (conversation.state === 'ai_handling') return 'AI';
  if (conversation.assignee) return conversation.assignee.initials || initialsOf(conversation.assignee.name);
  return '—';
}

/** Contact label; web chat ids are opaque so the backend supplies a friendly title. */
export function contactLabel(conversation: InboxConversation): string {
  const title = String(conversation.title || '').trim();
  if (title && title !== conversation.conversation_id) return title;
  if (conversation.channel === 'webchat') {
    const suffix = conversation.conversation_id.split(':').pop() || '';
    return `Web visitor ${suffix.slice(-6)}`;
  }
  if (conversation.channel === 'whatsapp' && /^\d+$/.test(conversation.conversation_id)) {
    const digits = conversation.conversation_id;
    if (digits.startsWith('62') && digits.length >= 10) {
      return `+62 ${digits.slice(2, 5)}-${digits.slice(5, 9)}-${digits.slice(9)}`;
    }
    return `+${digits}`;
  }
  if (conversation.channel === 'messenger' || conversation.channel === 'instagram') {
    const peer = conversation.conversation_id.split(':').pop() || conversation.conversation_id;
    const label = conversation.channel === 'messenger' ? 'Messenger user' : 'Instagram user';
    return `${label} ${peer.slice(-6)}`;
  }
  return conversation.conversation_id;
}

export function waitingLabel(iso: string | null | undefined, now: number | Date = Date.now()): string {
  if (!iso) return '—';
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return '—';
  const current = typeof now === 'number' ? now : now.getTime();
  const minutes = Math.max(0, Math.floor((current - then) / 60_000));
  if (minutes < 1) return 'now';
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.floor(hours / 24);
  return `${days}d`;
}

export function matchesFilter(
  conversation: InboxConversation,
  filter: InboxFilter,
  me: string | null | undefined,
): boolean {
  switch (filter) {
    case 'needs_you':
      return conversation.state === 'needs_human';
    case 'mine':
      return Boolean(me && conversation.assignee?.id === me);
    case 'ai_handling':
      return conversation.state === 'ai_handling';
    case 'closed':
      return conversation.state === 'closed';
    case 'all':
    default:
      return true;
  }
}

export function matchesChannel(conversation: InboxConversation, channel: InboxChannel | 'all'): boolean {
  return channel === 'all' || conversation.channel === channel;
}

export function matchesSearch(conversation: InboxConversation, query: string): boolean {
  const q = query.trim().toLocaleLowerCase();
  if (!q) return true;
  return [contactLabel(conversation), conversation.last_message ?? '', conversation.conversation_id]
    .some((value) => String(value).toLocaleLowerCase().includes(q));
}

/** Needs-you first, then newest activity. Mirrors Intercom's queue ordering. */
export function sortConversations(items: InboxConversation[]): InboxConversation[] {
  return [...items].sort((a, b) => {
    const needs = Number(b.state === 'needs_human') - Number(a.state === 'needs_human');
    if (needs !== 0) return needs;
    const at = Date.parse(a.last_message_at ?? a.waiting_since ?? '') || 0;
    const bt = Date.parse(b.last_message_at ?? b.waiting_since ?? '') || 0;
    return bt - at;
  });
}

export function visibleConversations(
  items: InboxConversation[],
  filter: InboxFilter,
  channel: InboxChannel | 'all',
  query: string,
  me: string | null | undefined,
): InboxConversation[] {
  return sortConversations(
    items.filter(
      (item) =>
        matchesFilter(item, filter, me) &&
        matchesChannel(item, channel) &&
        matchesSearch(item, query),
    ),
  );
}

export function nextIndex(current: number, length: number, delta: number): number {
  if (length <= 0) return -1;
  if (current < 0) return delta >= 0 ? 0 : length - 1;
  return Math.min(length - 1, Math.max(0, current + delta));
}
