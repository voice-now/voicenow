'use client';

import { AuthAside, AuthBrand } from '@/components/auth/auth-brand';
import { ConsoleIllustration } from '@/components/vn/console-state';
import { TRIAL_D24 } from '@/lib/d24';
import { useT } from '@/lib/i18n/use-t';

/**
 * Kerangka `/start` dengan panel brand di desktop dan formulir di kanan.
 * Ilustrasi profil mengikuti judul formulir pada semua lebar.
 */
export function StartShell({
  stepLabel,
  title,
  lead,
  children,
  footer,
  wide = false,
  illustrateStart = false,
}: {
  stepLabel: string;
  title: string;
  lead?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  wide?: boolean;
  illustrateStart?: boolean;
}) {
  const { t } = useT();
  const copy = t.onboarding.start;
  return (
    <div className="min-h-dvh bg-[hsl(var(--background))] lg:grid lg:grid-cols-2">
      <AuthAside
        ariaLabel={t.auth.signup.asideLabel}
        tagline={t.auth.brand.tagline}
        headline={copy.setupTitle}
        features={copy.setupFeatures.map(line => line
          .replace('{days}', String(TRIAL_D24.days))
          .replace('{credits}', String(TRIAL_D24.credits)))}
        footnote={copy.setupNote}
      />

      <main className="flex min-h-dvh flex-col justify-start px-4 py-5 sm:justify-center sm:px-6 sm:py-10">
        <div className={wide ? "mx-auto w-full max-w-[640px]" : "mx-auto w-full max-w-[400px]"}>
          <div className="mb-4 lg:hidden sm:mb-8">
            <AuthBrand />
          </div>

          <div className="flex flex-col gap-4 sm:gap-6">
            <header className={illustrateStart ? 'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4' : undefined}>
              <div className="min-w-0 space-y-2">
                <p className="text-xs font-medium text-[hsl(var(--muted-foreground))]">{stepLabel}</p>
                <h1 className="text-xl font-semibold leading-tight tracking-[var(--tracking-display)] text-[hsl(var(--foreground))] sm:text-2xl">
                  {title}
                </h1>
                {lead ? <p className="max-w-prose text-sm leading-relaxed text-[hsl(var(--muted-foreground))]">{lead}</p> : null}
              </div>
              {illustrateStart && (
                <div className="aspect-[238/400] w-[clamp(5.5rem,23vw,6.5rem)] shrink-0">
                  <ConsoleIllustration kind="start" animate sizes="(min-width: 512px) 104px, 23vw" className="w-full sm:w-full" />
                </div>
              )}
            </header>

            <div>{children}</div>

            {footer ? (
              <div className="flex flex-col gap-3 border-t border-[hsl(var(--border))] pt-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:pt-4">
                {footer}
              </div>
            ) : null}
          </div>
        </div>
      </main>
    </div>
  );
}
