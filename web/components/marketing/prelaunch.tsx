'use client';

import Link from 'next/link';
import { Logo } from '@/components/brand/logo';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';
import { LocaleSwitcher } from './locale-switcher';
import { NotifyMe } from './notify-me';

// LF-030: `resume` = shown inside onboarding, where the visitor may already have a saved
// draft; a "Sign in" link there would loop back to this page.
export function ComingSoon({ existingAccess, resume }: { existingAccess?: () => void; resume?: boolean }) {
  const { launchLocale: locale } = useT();
  const en = locale === 'en';
  return <main lang={locale} className="marketing-scope mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-5 py-10 sm:py-16">
    <div className="mb-6 flex items-center justify-between gap-4"><Link href="/" aria-label={en ? 'Voice Now home' : 'Beranda Voice Now'}><Logo className="h-8 w-auto" /></Link><LocaleSwitcher launch /></div>
    <div className="overflow-hidden rounded-xl border border-border bg-card shadow-sm">
      <div className="border-b border-border bg-accent/50 px-6 py-7 sm:px-10 sm:py-9">
        <p className="text-sm font-semibold text-primary">{en ? 'Coming soon' : 'Segera hadir'}</p>
        <h1 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">{en ? 'We are preparing Voice Now' : 'Voice Now sedang kami siapkan'}</h1>
        <p className="mt-4 max-w-lg leading-relaxed text-muted-foreground">{en ? 'New accounts, trials and checkout are not open yet. You can explore the voice demo while we prepare the service.' : 'Pendaftaran akun baru, trial, dan pembayaran belum dibuka. Sambil menunggu, Anda dapat mencoba demo suara.'}</p>
        {resume && <p className="mt-3 max-w-lg leading-relaxed text-muted-foreground" data-testid="prelaunch-resume-note">{en ? 'If you already started setting up a business, your draft stays saved and you can continue from your last step once setup opens.' : 'Bila Anda sudah mulai menyiapkan bisnis, drafnya tetap tersimpan dan bisa dilanjutkan dari langkah terakhir begitu penyiapan dibuka.'}</p>}
      </div>
      <div className="space-y-5 px-6 py-7 sm:px-10 sm:py-8">
        <div><h2 className="font-semibold">{en ? 'Explore Voice Now' : 'Kenali Voice Now'}</h2><p className="mt-1 text-sm leading-relaxed text-muted-foreground">{en ? 'Try a conversation with our voice agent, or ask to be notified when registration opens.' : 'Coba berbincang dengan agen suara kami, atau minta kabar saat pendaftaran dibuka.'}</p></div>
        <Button asChild className="min-h-11 w-full rounded-lg sm:w-auto"><Link href="/#demo">{en ? 'Try the demo' : 'Coba demo'}</Link></Button>
        <NotifyMe />
      </div>
      {!resume && <div className="border-t px-6 py-4 text-sm text-muted-foreground sm:px-10">
        <span>{en ? 'Already have an account?' : 'Sudah punya akun?'}</span>{' '}
        {existingAccess ? <button type="button" onClick={existingAccess} className="min-h-11 font-medium text-primary underline underline-offset-4">{en ? 'Sign in' : 'Masuk'}</button> : <Link href="/login" className="inline-flex min-h-11 items-center font-medium text-primary underline underline-offset-4">{en ? 'Sign in' : 'Masuk'}</Link>}
      </div>}
    </div>
  </main>;
}
