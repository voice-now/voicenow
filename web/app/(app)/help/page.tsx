'use client';

import { useEffect } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { SettingsHelpSection } from '@/components/settings/help-section';
import { useT } from '@/lib/i18n/use-t';

/**
 * `/help` mempertahankan deep-link dan bookmark lama; konten utamanya sekarang berada di
 * `Pengaturan -> Bantuan & FAQ` (/settings#set-help).
 */
export default function HelpPage() {
  const router = useRouter();
  const { locale, t } = useT();
  const en = locale === 'en';

  useEffect(() => {
    router.replace('/settings#set-help');
  }, [router]);

  return (
    <div className="space-y-4">
      <div className="panel panel-pad flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {en
            ? 'Service status, FAQs, and contact details are centralized in Settings.'
            : 'Status layanan, pertanyaan umum, dan kontak kini tersedia terpusat di Pengaturan.'}
        </p>
        <Link href="/settings#set-help" className="btn btn--primary btn--sm">
          {t.account.settings.sections.help}
        </Link>
      </div>
      <div className="panel panel-pad">
        <SettingsHelpSection />
      </div>
    </div>
  );
}
