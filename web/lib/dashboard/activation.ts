/**
 * Satu sumber kelengkapan untuk dashboard (K13/K17, §6.2).
 *
 * Sebelumnya dashboard menghitung sinyal aktivasi sendiri di dalam `page.tsx`,
 * sementara sidebar dan halaman Agen punya ringkasan sendiri — tiga tempat yang
 * bisa berbeda pendapat tentang "sudah lengkap atau belum". Semua yang butuh
 * progres aktivasi memakai fungsi di sini.
 */

export type ActivationSignals = {
  hasBasics: boolean;
  hasVoice: boolean;
  hasKnowledge: boolean;
  hasFlow: boolean;
  flowReady: boolean;
  hasTestCall: boolean;
  published: boolean;
  /** WhatsApp tersambung (tenant `active`). Langkah 5 baru selesai di sini, bukan saat terbit. */
  connected: boolean;
};

export type ActivationKey = 'tugas' | 'knowledge' | 'flow' | 'test' | 'publish';

export type ActivationStep = {
  key: ActivationKey;
  labelKey: string;
  done: boolean;
  href: string;
};

/** Lima langkah aktivasi, urutan tetap (K17): tugas & suara, pengetahuan,
 *  tinjau alur agen, uji panggilan, terbitkan. */
export function activationSteps(signals: ActivationSignals): ActivationStep[] {
  return [
    { key: 'tugas', labelKey: 'basics', done: signals.hasBasics && signals.hasVoice, href: '/agents/config' },
    { key: 'knowledge', labelKey: 'knowledge', done: signals.hasKnowledge, href: '/knowledge' },
    { key: 'flow', labelKey: 'flow', done: signals.hasFlow && signals.flowReady, href: '/agents/alur' },
    { key: 'test', labelKey: 'test', done: signals.hasTestCall, href: '/agents/uji' },
    // Sudah terbit tetapi kanal WhatsApp belum tertaut: langkahnya menjadi "Hubungkan WhatsApp".
    signals.published
      ? { key: 'publish', labelKey: 'connect', done: signals.connected, href: '/connect' }
      : { key: 'publish', labelKey: 'publish', done: signals.connected, href: '/agents/config' },
  ];
}

export function summarize(steps: ActivationStep[]): { done: number; total: number; remaining: number; pct: number } {
  const total = steps.length;
  const done = steps.filter((s) => s.done).length;
  const remaining = total - done;
  return { done, total, remaining, pct: total === 0 ? 0 : Math.round((done / total) * 100) };
}

/** Tiga isi Pengetahuan yang menentukan jawaban agen (kartu rel fase aktif). */
export function knowledgeChecks(draft: Record<string, unknown>, liveDocumentCount?: number): Array<{ key: string; done: boolean; href: string }> {
  const kb = (draft.kb_basic ?? {}) as Record<string, unknown>;
  const knowledge = (draft.knowledge ?? {}) as Record<string, unknown>;
  const services = (kb.services ?? draft.services ?? []) as unknown;
  const docs = liveDocumentCount ?? Number(knowledge.documentCount ?? draft.documentCount ?? 0);
  return [
    { key: 'hours', done: Boolean(kb.business_hours), href: '/knowledge' },
    { key: 'services', done: Array.isArray(services) ? services.length > 0 : Boolean(services), href: '/knowledge' },
    { key: 'docs', done: docs > 0, href: '/knowledge' },
  ];
}
