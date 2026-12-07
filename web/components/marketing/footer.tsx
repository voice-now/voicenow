'use client';

import Link from 'next/link';
import { useT } from '@/lib/i18n/use-t';
import { Logo } from '@/components/brand/logo';
import { useMarketingSignup } from './notify-me';
import { CompanyIdentity } from './company-identity';

export function MarketingFooter() {
  const { t } = useT();
  const signup = useMarketingSignup();
  return (
    <footer className="border-t border-border bg-card">
      <div className="mx-auto grid max-w-7xl gap-10 px-4 py-14 md:grid-cols-[1.6fr_1fr_1fr_1fr]">
        <div>
          <Link href="/" className="mb-4 flex items-center gap-2 text-base font-semibold">
            <Logo variant="symbol" className="h-8 w-8 rounded-lg bg-secondary p-1 object-contain" />
            <span className="font-semibold tracking-tight">Voice Now</span>
          </Link>
          <p className="max-w-xs text-sm leading-relaxed text-muted-foreground">{t.footer.brandDesc}</p>
          <div className="mt-6 border-t border-border pt-5"><CompanyIdentity footer /></div>
        </div>
        {t.footer.cols.map((col) => (
          <div key={col.h}>
            <h4 className="mb-4 text-sm font-semibold">{col.h}</h4>
            <ul className="space-y-2.5 text-sm text-muted-foreground">
              {col.ls.map(([label, href]) => (
                <li key={label}>
                  <Link href={href === '/signup' ? signup.href : href} className="transition-colors hover:text-primary">
                    {href === '/signup' && signup.closed ? signup.label : label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t border-border">
        <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-3 px-4 py-6 text-xs text-muted-foreground sm:flex-row">
          <p>© {new Date().getFullYear()} {t.footer.copyright}</p>
          <p>{t.footer.tagline}</p>
        </div>
      </div>
    </footer>
  );
}
