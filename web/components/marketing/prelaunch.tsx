'use client';

import Link from 'next/link';
import { Logo } from '@/components/brand/logo';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { LocaleSwitcher } from './locale-switcher';

/**
 * Placeholder for a screen this build does not ship yet.
 *
 * The self-hosted build has no admission gate: accounts are open, so this is a
 * plain "not in this build yet" notice instead of a launch/trial funnel, and it
 * links only to routes that exist here (`/dashboard`, `/help`, `/login`).
 *
 * LF-030: `resume` = shown inside onboarding, where the visitor may already have a saved
 * draft; a "Sign in" link there would loop back to this page.
 */
export function ComingSoon({ existingAccess, resume }: { existingAccess?: () => void; resume?: boolean }) {
  const { launchLocale: locale } = useT();
  const en = locale === 'en';
  return <main lang={locale} className="marketing-scope mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-5 py-10 sm:py-16">
    <div className="mb-6 flex items-center justify-between gap-4"><Link href="/" aria-label={en ? 'Voice Now home' : 'Beranda Voice Now'}><Logo className="h-8 w-auto" /></Link><LocaleSwitcher launch /></div>
    <div className="overflow-hidden rounded-xl border border-border bg-card shadow-sm">
      <div className="border-b border-border bg-accent/50 px-6 py-7 sm:px-10 sm:py-9">
        <p className="text-sm font-semibold text-primary">{en ? 'Not in this build yet' : 'Belum ada di build ini'}</p>
        <h1 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">{en ? 'This screen is not enabled here' : 'Layar ini belum diaktifkan'}</h1>
        <p className="mt-4 max-w-lg leading-relaxed text-muted-foreground">{en ? 'This part of the setup is still being built for the self-hosted release. Everything that is ready — the inbox, the agent setup, channels and settings — is reachable from the dashboard.' : 'Bagian penyiapan ini masih dikerjakan untuk rilis self-hosted. Yang sudah siap — inbox, penyiapan agen, kanal, dan pengaturan — bisa dibuka dari dasbor.'}</p>
        {resume && <p className="mt-3 max-w-lg leading-relaxed text-muted-foreground" data-testid="prelaunch-resume-note">{en ? 'Your draft stays saved; you can continue from your last step once this screen ships.' : 'Draf Anda tetap tersimpan dan bisa dilanjutkan dari langkah terakhir begitu layar ini tersedia.'}</p>}
      </div>
      <div className="space-y-5 px-6 py-7 sm:px-10 sm:py-8">
        <div><h2 className="font-semibold">{en ? 'Where to go now' : 'Lanjut ke mana'}</h2><p className="mt-1 text-sm leading-relaxed text-muted-foreground">{en ? 'Open the dashboard to continue setting up, or read the setup guide in Help.' : 'Buka dasbor untuk melanjutkan penyiapan, atau baca panduan di Bantuan.'}</p></div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button asChild className="min-h-11 w-full rounded-lg sm:w-auto"><Link href="/dashboard">{en ? 'Open the dashboard' : 'Buka dasbor'}</Link></Button>
          <Button asChild variant="outline" className="min-h-11 w-full rounded-lg sm:w-auto"><Link href="/help">{en ? 'Help' : 'Bantuan'}</Link></Button>
        </div>
      </div>
      {!resume && <div className="border-t px-6 py-4 text-sm text-muted-foreground sm:px-10">
        <span>{en ? 'Already have an account?' : 'Sudah punya akun?'}</span>{' '}
        {existingAccess ? <button type="button" onClick={existingAccess} className="min-h-11 font-medium text-primary underline underline-offset-4">{en ? 'Sign in' : 'Masuk'}</button> : <Link href="/login" className="inline-flex min-h-11 items-center font-medium text-primary underline underline-offset-4">{en ? 'Sign in' : 'Masuk'}</Link>}
      </div>}
    </div>
  </main>;
}
