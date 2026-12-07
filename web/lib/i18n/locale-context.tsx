'use client';

import { createContext, useCallback, useEffect, useState, type ReactNode } from 'react';

export type Locale = 'id' | 'en';

export const LocaleContext = createContext<{
  locale: Locale;
  launchLocale: Locale;
  setLocale: (l: Locale) => void;
} | null>(null);

/**
 * `initial` datang dari resolveServerLocale() di root layout (cookie → Accept-Language → id),
 * jadi HTML server dan render pertama klien selalu sama — tanpa flash, tanpa hydration mismatch.
 */
export function LocaleProvider({ initial = 'id', initialChoice, children }: { initial?: Locale; initialChoice?: Locale; children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(initial);
  const [launchLocale, setLaunchLocale] = useState<Locale>(initialChoice ?? 'en');

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  const setLocale = useCallback((l: Locale) => {
    document.cookie = `vn_locale=${l}; path=/; max-age=31536000; SameSite=Lax`;
    setLaunchLocale(l);
    setLocaleState(l);
  }, []);

  return <LocaleContext.Provider value={{ locale, launchLocale, setLocale }}>{children}</LocaleContext.Provider>;
}
