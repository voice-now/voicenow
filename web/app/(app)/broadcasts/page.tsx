'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { listDrafts } from '@/lib/broadcasts';
import { useT } from '@/lib/i18n/use-t';
import { apiErrorMessage } from '@/lib/i18n/errors';

export default function Broadcasts() {
  const { locale, t } = useT();
  const en = locale === 'en';
  const [offset, setOffset] = useState(0);
  const query = useQuery({ queryKey: ['broadcast-drafts', offset], queryFn: () => listDrafts(offset) });

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {en
          ? 'Prepare campaign drafts and simulate eligible WhatsApp recipients safely.'
          : 'Siapkan pesan dan simulasikan calon audiens secara aman sebelum pengiriman nyata.'}
      </p>

      <div className="studio-split--wide grid gap-4">
        <section className="panel overflow-hidden">
          <div className="panel-head">
            <div className="panel-head__text">
              <h2 className="panel-title">{en ? 'Draft messages' : 'Draf pesan'}</h2>
              <p className="panel-sub">
                {query.data
                  ? (en ? `${query.data.items.length} drafts loaded` : `${query.data.items.length} draf dimuat`)
                  : t.common.shell.loading}
              </p>
            </div>
            <Link href="/broadcasts/new" className="btn btn--primary btn--sm">
              {en ? 'New draft' : 'Buat draf'}
            </Link>
          </div>

          <div className="panel-body">
            {query.isPending ? (
              <div className="panel-pad">
                <p role="status" className="text-sm text-muted-foreground">{t.common.shell.loading}</p>
              </div>
            ) : query.isError ? (
              <div className="panel-pad flex flex-wrap items-center gap-3">
                <p role="alert" className="text-sm">{apiErrorMessage(query.error, t.common.httpError)}</p>
                <button type="button" className="btn btn--sm" onClick={() => void query.refetch()}>
                  {en ? 'Retry' : 'Coba lagi'}
                </button>
              </div>
            ) : query.data && query.data.items.length === 0 ? (
              <div className="panel-pad flex flex-col items-center gap-3 py-8 text-center">
                <Image
                  src="/images/blush-broadcast-empty.png"
                  alt=""
                  width={400}
                  height={264}
                  unoptimized
                  data-illustration="broadcast"
                  className="h-auto w-full max-w-[200px] sm:max-w-[230px]"
                />
                <h3 className="text-sm font-semibold">
                  {en ? 'No broadcast drafts yet' : 'Belum ada draf broadcast'}
                </h3>
                <p className="max-w-[44ch] text-xs leading-relaxed text-muted-foreground">
                  {en
                    ? 'Your saved drafts will appear here. Prepare contacts, permission references, and audience size with zero WhatsApp dispatches.'
                    : 'Draf yang Anda simpan akan muncul di sini. Uji kecocokan segmen dan izin promosi dengan pengiriman nol ke WhatsApp.'}
                </p>
              </div>
            ) : query.data ? (
              <>
                <div>
                  {query.data.items.map((item) => (
                    <Link className="list-row" href={`/broadcasts/${item.id}`} key={item.id}>
                      <span className="list-row__main">
                        <span className="list-row__title">{item.name}</span>
                        <span className="list-row__meta">
                          {item.segment || (en ? 'All contacts in draft' : 'Semua kontak dalam draf')}
                        </span>
                      </span>
                      <span className="list-row__aside text-xs text-primary">
                        {en ? 'Open' : 'Buka'}
                      </span>
                    </Link>
                  ))}
                </div>
                {offset > 0 || query.data.has_more ? (
                  <div className="panel-foot">
                    <button
                      type="button"
                      className="btn btn--sm"
                      disabled={offset === 0}
                      onClick={() => setOffset(offset - 25)}
                    >
                      {en ? 'Previous' : 'Sebelumnya'}
                    </button>
                    <button
                      type="button"
                      className="btn btn--sm"
                      disabled={!query.data.has_more}
                      onClick={() => setOffset(offset + 25)}
                    >
                      {en ? 'Next' : 'Berikutnya'}
                    </button>
                  </div>
                ) : null}
              </>
            ) : null}
          </div>
        </section>

        <aside className="panel panel-pad space-y-4">
          <div className="space-y-1">
            <h2 className="panel-title">
              {en ? 'Simulation and consent safeguards' : 'Aturan simulasi dan izin promosi'}
            </h2>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {en
                ? 'Every broadcast draft is validated against opt-in records before reaching WhatsApp.'
                : 'Setiap draf divalidasi terhadap izin promosi dan pencabutan sebelum menyentuh WhatsApp.'}
            </p>
          </div>

          <dl className="kv">
            <div>
              <dt>{en ? 'Messages sent' : 'Pesan terkirim'}</dt>
              <dd>{en ? '0 (simulation only)' : '0 (mode simulasi)'}</dd>
            </div>
            <div>
              <dt>{en ? 'Opt-in check' : 'Verifikasi izin'}</dt>
              <dd>{en ? 'Required per recipient' : 'Wajib per kontak'}</dd>
            </div>
            <div>
              <dt>{en ? 'Opt-out handling' : 'Penolakan kontak'}</dt>
              <dd>{en ? 'Filtered out automatically' : 'Tersaring otomatis'}</dd>
            </div>
          </dl>

          <div className="flex flex-wrap gap-2">
            <Link href="/settings#set-channels" className="btn btn--sm">
              {t.account.settings.sections.channels}
            </Link>
            <Link href="/settings#set-privacy" className="btn btn--quiet btn--sm">
              {t.account.settings.sections.privacy}
            </Link>
          </div>
        </aside>
      </div>
    </div>
  );
}
