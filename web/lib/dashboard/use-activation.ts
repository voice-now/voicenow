'use client';

import { useQuery } from '@tanstack/react-query';
import { listDocuments } from '@/lib/api';
import { fetchFlow } from '@/lib/flow/api';
import { qk, useAgentMe, useCallsList, usePersonas } from '@/lib/queries';
import { effectivePersonaId, findPersona, personaDisplay } from '@/lib/persona-cards';
import { activationSteps, summarize } from '@/lib/dashboard/activation';

/** Tenant belum menerima pelanggan: belum terbit, sedang disiapkan, atau menunggu QR. */
export const SETUP_STATUSES = ['draft', 'provisioning', 'awaiting_qr'];

const DAY_MS = 86_400_000;

/**
 * Satu sumber "di mana pemilik sekarang" untuk halaman Mulai, empty state halaman
 * lain, dan widget support. Semua query di sini sudah dipakai halaman lain dan
 * di-cache react-query, jadi memanggil hook ini di beberapa tempat tidak menambah
 * permintaan.
 */
export function useActivation() {
  const agentQ = useAgentMe();
  const flowQ = useQuery({ queryKey: ['flow'], queryFn: fetchFlow, staleTime: 30_000 });
  const callsQ = useCallsList({ limit: '4' });
  const personasQ = usePersonas();
  // Dokumen adalah sumber kebenaran untuk sinyal pengetahuan. Draft
  // `knowledge.documentCount` bisa kosong/basi pada tenant yang sudah upload
  // lewat endpoint RAG (bug 23 Nov 2026); saat server belum mengirim angka
  // tersebut, daftar dokumen menjadi fallback yang akurat. Bila server sudah
  // mengirim documentCount/kb_basic, query tambahan ini tidak dijalankan.
  const initialDraft = (agentQ.data?.draft ?? {}) as Record<string, unknown>;
  const initialKnowledge = (initialDraft.knowledge ?? {}) as Record<string, unknown>;
  const initialKb = (initialDraft.kb_basic ?? {}) as Record<string, unknown>;
  const needsLiveDocs = Boolean(agentQ.data) && initialKnowledge.documentCount == null && !initialKb.business_hours;
  const docsQ = useQuery({
    queryKey: qk.knowledge(),
    queryFn: listDocuments,
    staleTime: 30_000,
    enabled: needsLiveDocs,
  });

  const me = agentQ.data;
  const draft = (me?.draft ?? {}) as Record<string, unknown>;
  const published = (me?.published ?? {}) as Record<string, unknown>;
  const status = String(me?.status || '');
  const persona = findPersona(personasQ.data?.personas ?? [], effectivePersonaId(draft, published));
  const personaName = persona ? personaDisplay(persona).short : 'Agen';
  const flow = flowQ.data;
  // /api/agents/me tidak membawa jenis bisnis; konteks alur membacanya dari tenants.vertical.
  const vertical = String(flow?.context?.vertical || draft.vertical || '');
  const knowledge = (draft.knowledge ?? {}) as Record<string, unknown>;
  const kb = (draft.kb_basic ?? {}) as Record<string, unknown>;
  const isPublished = Boolean(me?.published_at);
  const actualDocumentCount = docsQ.data ? docsQ.data.documents.length : undefined;

  const steps = activationSteps({
    hasBasics: Boolean(me?.name && vertical),
    hasVoice: Boolean(effectivePersonaId(draft, published) || draft.voice_id),
    hasKnowledge: Boolean((actualDocumentCount ?? knowledge.documentCount) || kb.business_hours),
    // §6.2: selesai = alur terbit ada, tanpa draf tertunda, dan lolos pemeriksaan.
    hasFlow: Boolean(flow?.published?.needs?.some((n) => n.on)),
    flowReady: Boolean(flow) && !flow?.dirty && !(flow?.checks ?? []).some((c) => c.level === 'error'),
    hasTestCall: (callsQ.data?.items?.length ?? 0) > 0,
    published: isPublished,
    connected: status === 'active',
  });
  const summary = summarize(steps);
  const current = steps.find((s) => !s.done) ?? null;
  // ponytail: tenant yang tidak pernah menautkan kanal dibuang sweep setelah ±7 hari
  // dihitung dari pembuatannya; terbit
  // terjadi lebih dulu, jadi terbit + 7 hari adalah tanggal yang aman (tidak terlambat).
  const qrDeadline = isPublished && status !== 'active'
    ? new Date(new Date(me!.published_at as string).getTime() + 7 * DAY_MS).toISOString()
    : null;

  return {
    loading: !me || flowQ.isPending,
    setup: Boolean(me) && SETUP_STATUSES.includes(status),
    status,
    businessName: me?.name || '',
    personaName,
    templateId: flow?.draft?.template ?? null,
    steps,
    summary,
    current,
    knowledgeCount: actualDocumentCount,
    qrDeadline,
  };
}
