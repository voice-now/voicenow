'use client';

import { useMarketingSignup } from '@/components/marketing/notify-me';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { Sheet, SheetContent, SheetTrigger, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import { Menu } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useT } from '@/lib/i18n/use-t';
import { getSupabase } from '@/lib/supabase';
import { LocaleSwitcher } from './locale-switcher';
import { Logo } from '@/components/brand/logo';

export function MarketingNavbar() {
  const [open, setOpen] = useState(false);
  // Default logged-out: prerendered HTML dan render pertama client identik (tanpa hydration mismatch);
  // mayoritas pengunjung landing page memang belum login.
  const [authed, setAuthed] = useState(false);
  const { t } = useT();
  const signup = useMarketingSignup();

  useEffect(() => {
    let cancelled = false;
    let sub: { subscription: { unsubscribe: () => void } } | null = null;
    try {
      getSupabase().auth.getSession().then(({ data }) => {
        if (!cancelled) setAuthed(Boolean(data.session));
      });
      const { data } = getSupabase().auth.onAuthStateChange((_event, session) => {
        setAuthed(Boolean(session));
      });
      sub = data;
    } catch {
      // Supabase env belum diset — biarkan navbar tetap tampil sebagai logged-out.
    }
    return () => {
      cancelled = true;
      sub?.subscription.unsubscribe();
    };
  }, []);

  const navLinks = [
    { href: '/#top', label: t.navbar.beranda },
    { href: '/booking', label: t.navbar.booking },
    { href: '/use-case', label: t.navbar.industri },
    { href: '/#keamanan', label: t.navbar.keamanan },
    { href: '/language', label: t.languagePage.navLabel },
    { href: '/#faq', label: t.navbar.faq },
  ];
  return (
    <header className="sticky top-0 z-50 border-b border-border bg-card">
      <div className="mx-auto flex h-[56px] max-w-7xl items-center justify-between px-4">
        <Link href="/" className="flex shrink-0 items-center gap-2.5 text-base font-semibold">
          <Logo className="hidden h-7 w-auto object-contain sm:block" />
          <Logo variant="symbol" className="h-8 w-8 rounded-lg bg-secondary p-1 object-contain sm:hidden" />
          <span className="font-semibold tracking-tight sm:hidden max-[359px]:hidden">Voice Now</span>
        </Link>

        <nav className="hidden items-center gap-1 lg:flex" aria-label="Primary">
          {navLinks.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className="rounded-lg px-3 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            >
              {l.label}
            </Link>
          ))}
          <span className="ml-2">
            <LocaleSwitcher />
          </span>
        </nav>

        <div className="flex items-center gap-2.5">
          {authed ? (
            <Link href="/dashboard" className="hidden rounded-lg px-3 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground sm:inline-flex">
              {t.navbar.dashboard}
            </Link>
          ) : (
            <Link href="/login" className="hidden rounded-lg px-3 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground sm:inline-flex">
              {t.navbar.login}
            </Link>
          )}
          {/* TRIAL-CTA-20261120: trial juga terlihat di header HP (sebelumnya hanya di menu). */}
          <Button asChild className="h-9 rounded-lg px-4 font-semibold sm:px-5">
            <Link href={signup.href}>{signup.closed ? signup.label : t.navbar.cta}</Link>
          </Button>

          {/* Mobile menu */}
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetTrigger asChild className="lg:hidden">
              <Button variant="outline" size="icon" className="h-9 w-9 rounded-lg" aria-label="Open menu">
                <Menu size={18} />
              </Button>
            </SheetTrigger>
            <SheetContent side="right" className="marketing-scope w-[300px] border-border bg-card">
              <SheetHeader>
                <SheetTitle className="text-left">{t.navbar.menuTitle}</SheetTitle>
              </SheetHeader>
              <div className="mt-6 flex flex-col gap-1">
                {navLinks.map((l) => (
                  <Link
                    key={l.href}
                    href={l.href}
                    onClick={() => setOpen(false)}
                    className="rounded-lg px-3 py-2.5 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
                  >
                    {l.label}
                  </Link>
                ))}
                <div className="flex justify-center py-2">
                  <LocaleSwitcher />
                </div>
                <div className="my-2 h-px bg-border" />
                <Button asChild className="min-h-11 w-full rounded-lg font-semibold">
                  <Link href={signup.href} onClick={() => setOpen(false)}>
                    {signup.closed ? signup.label : t.navbar.ctaMobile}
                  </Link>
                </Button>
                <Button asChild variant="outline" className="min-h-11 w-full rounded-lg">
                  <Link href={authed ? '/dashboard' : '/login'} onClick={() => setOpen(false)}>
                    {authed ? t.navbar.dashboard : t.navbar.login}
                  </Link>
                </Button>
                <p className="mt-2 text-center text-xs text-muted-foreground">{t.navbar.footnote}</p>
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </div>
    </header>
  );
}
