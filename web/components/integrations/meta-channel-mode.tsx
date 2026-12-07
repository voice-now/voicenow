'use client';

import Link from 'next/link';
import { Check } from 'lucide-react';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { metaSignupLabel, type MetaSignupLabel } from '@/lib/i18n/dictionaries/meta-signup';

/** Dua cara menghubungkan nomor WhatsApp. `standard` = nomor khusus Cloud API
 *  (tidak bisa dibuka di aplikasi WhatsApp); `coexistence` = aplikasi WhatsApp
 *  Business di HP tetap dipakai, panggilan telepon AI tidak tersedia. */
export type MetaSignupMode = 'standard' | 'coexistence';

export function MetaChannelMode({ value, onSelect }: {
  value: MetaSignupMode | null;
  onSelect: (mode: MetaSignupMode) => void;
}) {
  const { locale } = useT();
  const label = (key: MetaSignupLabel) => metaSignupLabel(key, locale);
  const standard = value === 'standard';
  const coexistence = value === 'coexistence';
  return (
    <section aria-labelledby="meta-channel-mode-title" className="space-y-3">
      <div>
        <h2 id="meta-channel-mode-title" className="text-base font-semibold">{label('modeTitle')}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{label('modeSub')}</p>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <Card className="flex flex-col gap-3 p-5 shadow-none">
          <h3 className="text-base font-semibold leading-snug">{label('modeStandardTitle')}</h3>
          <p className="text-[13px] leading-5 text-muted-foreground">{label('modeStandardBody')}</p>
          {/* Peringatan ini mengubah akses nomor secara permanen: umumkan sebagai alert. */}
          <p role="alert" className="rounded-md bg-warning-soft px-3 py-2 text-[13px] leading-5 text-warning">
            {label('modeStandardWarning')}
          </p>
          <Button
            variant="outline"
            aria-pressed={standard}
            onClick={() => onSelect('standard')}
            className={`mt-auto min-h-11 w-full focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 ${standard ? 'border-primary bg-accent text-accent-foreground' : ''}`}
          >
            {standard ? <Check aria-hidden className="size-4" /> : null}
            {label('modeStandardAction')}
          </Button>
        </Card>
        <Card className="flex flex-col gap-3 p-5 shadow-none">
          <h3 className="text-base font-semibold leading-snug">{label('modeCoexistenceTitle')}</h3>
          <p className="text-[13px] leading-5 text-muted-foreground">{label('modeCoexistenceBody')}</p>
          <p role="note" className="rounded-md bg-warning-soft px-3 py-2 text-[13px] leading-5 text-warning">
            {label('modeCoexistenceWarning')}
          </p>
          <Button
            variant="outline"
            aria-pressed={coexistence}
            onClick={() => onSelect('coexistence')}
            className={`mt-auto min-h-11 w-full focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 ${coexistence ? 'border-primary bg-accent text-accent-foreground' : ''}`}
          >
            {coexistence ? <Check aria-hidden className="size-4" /> : null}
            {label('modeCoexistenceAction')}
          </Button>
        </Card>
      </div>
      <div className="flex flex-col gap-1 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-x-4">
        <Link
          href="/guide/menghubungkan-whatsapp"
          className="text-sm font-medium text-primary underline underline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
        >
          {label('modeHelpLink')}
        </Link>
        <p className="text-xs text-muted-foreground">{label('modeRequirement')}</p>
      </div>
    </section>
  );
}
