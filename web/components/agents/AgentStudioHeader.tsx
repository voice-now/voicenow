'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { toast } from 'sonner';
import { Mic } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardFooter } from '@/components/ui/card';
import { cn } from '@/lib/utils';
import { useAgentMe, usePublishAgent } from '@/lib/queries';
import { useT } from '@/lib/i18n/use-t';
import { useFmt } from '@/lib/i18n/use-fmt';

/**
 * Nada badge status agen memakai token semantik, bukan warna mentah:
 * teal-soft untuk aktif, rose-soft untuk ditangguhkan, netral untuk draf.
 */
const STATUS_BADGE_TONE: Record<'active' | 'suspended' | 'draft', string> = {
  active: 'border-primary/30 bg-accent text-primary',
  suspended: 'border-[hsl(var(--danger-border))] bg-[hsl(var(--danger-soft))] text-[hsl(var(--destructive))]',
  draft: 'border-border bg-muted text-muted-foreground',
};

/**
 * Kepala Agent Studio (OPS-24).
 *
 * Satu identitas agen untuk sembilan tab: nama, status layanan suara dari
 * kesiapan nyata (`readiness`), waktu terbit, aksi `Uji suara`, dan satu tombol
 * terbit. Skala tipografinya mengikuti DESIGN.md: nama agen pada skala H1,
 * garis rambut 1px dari `Card` (tanpa bayangan berat), dan waktu terbit
 * memakai `tabular-nums` supaya angka tidak menggeser baris.
 *
 * Catatan penting soal tombol terbit: halaman `Identitas & sapaan` memiliki
 * SATU tombol "Terbitkan perubahan" yang lebih dulu mem-flush edit lokal lewat
 * PATCH lalu publish (kontrak ONB-P1). Karena itu kepala ini hanya menampilkan
 * tombol terbit pada tab lain, dan hanya ketika draf server memang berbeda dari
 * versi terbit (`dirty`). Hasilnya tetap satu tombol per layar, tidak ada jalur
 * publish kedua yang bisa menerbitkan data basi.
 */
export function AgentStudioHeader() {
  const { locale } = useT();
  const fmt = useFmt();
  const en = locale === 'en';
  const pathname = usePathname() || '';
  const { data: me } = useAgentMe();

  const displayName = me?.name || (en ? 'Your agent' : 'Agen Anda');
  const voiceLabel = me?.provider_published_at
    ? (en ? 'Published to voice service' : 'Terbit di layanan suara')
    : (en ? 'Voice publication unconfirmed' : 'Publikasi suara belum terkonfirmasi');
  const statusTone = me?.status === 'active'
    ? STATUS_BADGE_TONE.active
    : me?.status === 'suspended'
      ? STATUS_BADGE_TONE.suspended
      : STATUS_BADGE_TONE.draft;

  const publish = usePublishAgent();
  const showPublish = pathname !== '/agents/config' && me?.dirty === true;

  return (
    <Card className="min-w-0 shadow-none" data-testid="agent-studio-head">
      <CardContent className="flex flex-wrap items-start justify-between gap-4 p-4">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold leading-tight tracking-[-0.02em]" style={{ textWrap: 'balance' }}>{displayName}</h1>
            {me?.status ? (
              <Badge variant="outline" className={cn('rounded-full text-xs font-medium', statusTone)}>
                {me.status === 'active'
                  ? (en ? 'Active' : 'Aktif')
                  : me.status === 'suspended'
                    ? (en ? 'Suspended' : 'Ditangguhkan')
                    : (en ? 'Draft' : 'Draf')}
              </Badge>
            ) : null}
          </div>
          <p className="text-sm text-muted-foreground tabular-nums">
            {voiceLabel}
            {me?.provider_published_at ? `, ${en ? 'Published' : 'Terbit'} ${fmt.dateTime(me.provider_published_at)}` : `, ${en ? 'Awaiting confirmation' : 'Menunggu konfirmasi'}`}
            {me?.dirty ? `, ${en ? 'Unpublished changes' : 'Perubahan belum terbit'}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button asChild variant="outline" size="sm" className="border-border bg-card text-foreground shadow-none focus-visible:ring-2">
            <Link href="/agents/uji">
              <Mic size={14} aria-hidden />
              {en ? 'Test voice' : 'Uji suara'}
            </Link>
          </Button>
          {showPublish ? (
            <Button
              type="button"
              size="sm"
              className="shadow-none focus-visible:ring-2"
              onClick={() => publish.mutate(undefined, {
                onSuccess: () => toast.success(en ? 'Changes published.' : 'Perubahan diterbitkan.'),
                onError: () => toast.error(en ? 'Publication unconfirmed. Reload or retry.' : 'Publikasi belum terkonfirmasi. Muat ulang atau coba lagi.'),
              })}
              disabled={publish.isPending}
              data-testid="studio-publish"
            >
              {publish.isPending ? (en ? 'Publishing…' : 'Menerbitkan…') : (en ? 'Publish changes' : 'Terbitkan perubahan')}
            </Button>
          ) : null}
        </div>
      </CardContent>
      {!me?.provider_published_at ? (
        <CardFooter className="flex-wrap justify-between gap-3 border-t border-border px-4 py-3">
          <p className="text-xs text-muted-foreground">
            {en
              ? 'This agent has never been published, so it does not answer calls yet. Finish Identity & greeting, then publish there.'
              : 'Agen ini belum pernah terbit, jadi belum menjawab panggilan. Lengkapi Identitas & sapaan lalu terbitkan di sana.'}
          </p>
          <Button asChild variant="outline" size="sm" className="border-border bg-card text-foreground shadow-none focus-visible:ring-2">
            <Link href="/agents/config">{en ? 'Open identity' : 'Buka identitas'}</Link>
          </Button>
        </CardFooter>
      ) : null}
    </Card>
  );
}
