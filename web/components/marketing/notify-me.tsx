'use client';

import { useId } from 'react';
import { Button } from '@/components/ui/button';
import { usePrelaunch } from '@/components/prelaunch-state';
import { useT } from '@/lib/i18n/use-t';
import { LEGAL_ENTITY } from '@/lib/legal-entity';

const launchCopy = {
  en: {
    label: 'Get launch updates on WhatsApp',
    draft: 'Hi Voice Now! Could you let me know here when you launch in Bali?',
    hint: 'WhatsApp opens a draft. Your request can be recorded once you tap Send.',
  },
  id: {
    label: 'Kabari saya lewat WhatsApp',
    draft: 'Halo Voice Now! Boleh kabari saya di sini saat Voice Now diluncurkan di Bali?',
    hint: 'WhatsApp akan membuka draf. Permintaan Anda baru bisa dicatat setelah Anda menekan Kirim.',
  },
};

export function useMarketingSignup() {
  const { t } = useT();
  const closed = usePrelaunch();
  return { closed, href: closed ? '/signup' : '/signup?plan=trial', label: closed ? t.pricing.display.launchUpdates : t.hero.ctaTrial };
}

export function NotifyMe() {
  const { launchLocale } = useT();
  const hintId = useId();
  const copy = launchCopy[launchLocale];
  const url = new URL(`https://wa.me/${LEGAL_ENTITY.phone.replace(/\D/g, '')}`);
  url.searchParams.set('text', copy.draft);
  return (
    <div lang={launchLocale} className="space-y-2">
      <Button asChild variant="outline" className="h-auto min-h-11 max-w-full whitespace-normal rounded-lg px-4 py-2 text-center leading-snug">
        <a href={url.href} target="_blank" rel="noopener noreferrer" aria-describedby={hintId} data-launch-notice>
          {copy.label}
        </a>
      </Button>
      <p id={hintId} className="text-xs leading-relaxed text-muted-foreground">{copy.hint}</p>
    </div>
  );
}
