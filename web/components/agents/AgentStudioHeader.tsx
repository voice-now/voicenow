'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { toast } from 'sonner';
import { Mic } from 'lucide-react';
import { useAgentMe, usePersonas, usePublishAgent } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';
import { effectivePersonaId, findPersona, personaDisplay } from '@/lib/persona-cards';

/**
 * Kepala Agent Studio (OPS-24).
 *
 * Satu identitas agen untuk sembilan tab: nama, status layanan suara dari
 * kesiapan nyata (`readiness`), waktu terbit, aksi `Uji suara`, dan satu tombol
 * terbit.
 *
 * Catatan penting soal tombol terbit: halaman `Identitas & sapaan` memiliki
 * SATU tombol "Terbitkan perubahan" yang lebih dulu mem-flush edit lokal lewat
 * PATCH lalu publish (kontrak ONB-P1). Karena itu kepala ini hanya menampilkan
 * tombol terbit pada tab lain, dan hanya ketika draf server memang berbeda dari
 * versi terbit (`dirty`). Hasilnya tetap satu tombol per layar, tidak ada jalur
 * publish kedua yang bisa menerbitkan data basi.
 */
export function AgentStudioHeader() {
  const { t, locale } = useT();
  const fmt = useFmt();
  const en = locale === 'en';
  const pathname = usePathname() || '';
  const { data: me } = useAgentMe();
  const { data: personasResp } = usePersonas();

  const draft = (me?.draft ?? {}) as Record<string, unknown>;
  const published = (me?.published ?? {}) as Record<string, unknown>;
  const personas = personasResp?.personas ?? [];
  const persona = findPersona(personas, effectivePersonaId(draft, published));
  const displayName = me?.name || persona?.name || (en ? 'Your agent' : 'Agen Anda');
  const voiceLabel = me?.provider_published_at
    ? (en ? 'Published to voice service' : 'Terbit di layanan suara')
    : (en ? 'Voice publication unconfirmed' : 'Publikasi suara belum terkonfirmasi');
  const personaLabel = persona ? personaDisplay(persona).short : '';

  const publish = usePublishAgent();
  const showPublish = pathname !== '/agents/config' && me?.dirty === true;

  return (
    <section className="panel" data-testid="agent-studio-head">
      <div className="panel-pad flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold" style={{ textWrap: 'balance' }}>{displayName}</h2>
            {personaLabel ? <span className="pill" data-tone="neutral">{personaLabel}</span> : null}
            {me?.status ? (
              <span className="pill" data-tone={me.status === 'active' ? 'success' : me.status === 'suspended' ? 'danger' : 'neutral'}>
                {me.status === 'active'
                  ? (en ? 'Active' : 'Aktif')
                  : me.status === 'suspended'
                    ? (en ? 'Suspended' : 'Ditangguhkan')
                    : (en ? 'Draft' : 'Draf')}
              </span>
            ) : null}
          </div>
          <p className="text-sm text-muted-foreground">
            {voiceLabel}
            {me?.provider_published_at ? `, ${en ? 'Published' : 'Terbit'} ${fmt.dateTime(me.provider_published_at)}` : `, ${en ? 'Awaiting confirmation' : 'Menunggu konfirmasi'}`}
            {me?.dirty ? `, ${en ? 'Unpublished changes' : 'Perubahan belum terbit'}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link href="/agents/uji" className="btn">
            <Mic size={14} aria-hidden />
            {en ? 'Test voice' : 'Uji suara'}
          </Link>
          {showPublish ? (
            <button
              type="button"
              className="btn btn--primary"
              onClick={() => publish.mutate(undefined, {
                onSuccess: () => toast.success(en ? 'Changes published.' : 'Perubahan diterbitkan.'),
                onError: () => toast.error(en ? 'Publication unconfirmed. Reload or retry.' : 'Publikasi belum terkonfirmasi. Muat ulang atau coba lagi.'),
              })}
              disabled={publish.isPending}
              data-testid="studio-publish"
            >
              {publish.isPending ? (en ? 'Publishing…' : 'Menerbitkan…') : (en ? 'Publish changes' : 'Terbitkan perubahan')}
            </button>
          ) : null}
        </div>
      </div>
      {!me?.provider_published_at ? (
        <div className="panel-foot">
          <p className="text-xs text-muted-foreground">
            {en
              ? 'This agent has never been published, so it does not answer calls yet. Finish Identity & greeting, then publish there.'
              : 'Agen ini belum pernah terbit, jadi belum menjawab panggilan. Lengkapi Identitas & sapaan lalu terbitkan di sana.'}
          </p>
          <Link href="/agents/config" className="btn btn--sm">{en ? 'Open identity' : 'Buka identitas'}</Link>
        </div>
      ) : null}
    </section>
  );
}
