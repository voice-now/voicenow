'use client';

import { useT } from '@/lib/i18n/use-t';

export function LocaleSwitcher({ launch = false }: { launch?: boolean }) {
  const { locale: appLocale, launchLocale, setLocale } = useT();
  const locale = launch ? launchLocale : appLocale;
  const pill = 'px-2.5 py-1 text-xs font-semibold rounded-md transition-colors';
  const active = 'bg-card text-foreground shadow-sm border border-border';
  const idle = 'bg-transparent text-muted-foreground border border-transparent hover:text-foreground';
  return (
    <div className="inline-flex items-center gap-0.5 rounded-lg border border-border bg-secondary p-0.5" data-testid="locale-switcher">
      <button
        type="button"
        onClick={() => setLocale('id')}
        className={`${pill} ${locale === 'id' ? active : idle}`}
        aria-pressed={locale === 'id'}
        data-testid="locale-id"
      >
        ID
      </button>
      <button
        type="button"
        onClick={() => setLocale('en')}
        className={`${pill} ${locale === 'en' ? active : idle}`}
        aria-pressed={locale === 'en'}
        data-testid="locale-en"
      >
        EN
      </button>
    </div>
  );
}
