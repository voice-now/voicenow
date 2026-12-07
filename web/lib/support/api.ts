'use client';

import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/lib/api';

export type SupportLink = { label: string; href: string };
export type AiReply = { reply: string; links: SupportLink[]; handoff: boolean };
export type ChatTurn = { role: 'user' | 'assistant'; content: string; links?: SupportLink[]; handoff?: boolean };
export type SupportMessage = { id: string; role: 'owner' | 'ai' | 'staff'; body: string; created_at: string };
export type SupportConversation = { id: string; status: 'waiting' | 'answered' | 'closed'; created_at: string; updated_at: string };
export type SupportView = { conversation: SupportConversation | null; messages: SupportMessage[]; in_hours?: boolean };
export type Progress = { done: number; current: string; steps: { label: string; done: boolean }[] };

const post = <T,>(path: string, body: unknown) => apiFetch<T>(path, { method: 'POST', body: JSON.stringify(body) });

export const supportApi = {
  chat: (messages: ChatTurn[], progress: Progress) =>
    post<AiReply>('/api/support/chat', { messages: messages.map(({ role, content }) => ({ role, content })), progress }),
  escalate: (messages: ChatTurn[], progress: Progress) =>
    post<SupportView>('/api/support/escalate', { messages: messages.map(({ role, content }) => ({ role, content })), progress }),
  conversation: (seen: boolean) => apiFetch<SupportView>('/api/support/conversation', { params: { seen: seen ? '1' : '' } }),
  send: (body: string) => post<SupportView>('/api/support/conversation/messages', { body }),
};

export type QueueItem = { id: string; tenant_id: string; tenant_name: string; status: string; updated_at: string; created_at: string };
export type QueueView = { waiting: number; items: QueueItem[] };
export type AdminConversation = SupportView & { context: Record<string, unknown> };

export const supportAdminApi = {
  queue: () => apiFetch<QueueView>('/control/v1/admin/support'),
  get: (id: string) => apiFetch<AdminConversation>(`/control/v1/admin/support/${id}`),
  reply: (id: string, body: string) => post<SupportView>(`/control/v1/admin/support/${id}/reply`, { body }),
  close: (id: string) => post<SupportView>(`/control/v1/admin/support/${id}/close`, {}),
};

/** Jumlah percakapan yang menunggu staf — badge nav admin (polling 30 dtk). */
export function useSupportQueue(enabled = true) {
  return useQuery({ queryKey: ['support-queue'], queryFn: supportAdminApi.queue, refetchInterval: 30_000, retry: false, enabled });
}
