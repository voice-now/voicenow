import type { Metadata } from 'next';
import localFont from 'next/font/local';
import { JetBrains_Mono, Plus_Jakarta_Sans, Bricolage_Grotesque } from 'next/font/google';
import './globals.css';
import { Providers } from '@/components/providers';
import { LocaleProvider } from '@/lib/i18n/locale-context';
import { chosenLocale, resolveServerLocale } from '@/lib/i18n/server-locale';
import { SHARE_DEFAULTS } from '@/lib/seo';
import { getPrelaunch } from '@/lib/prelaunch-server';
import { siteUrl } from '@/lib/site-url';
import { PrelaunchStateProvider } from '@/components/prelaunch-state';
import { CallSessionProvider } from '@/components/marketing/call-session-provider';

const rubik = localFont({ src: '../public/fonts/rubik-latin.woff2', weight: '300 900', display: 'swap', variable: '--font-rubik' });
// OPS-01 (21 Nov 2026): Instrument Sans lokal untuk tema Operational. Hanya
// dipakai lewat scope .vn-console/.vn-onboard di globals.css; admin tetap
// Rubik dan marketing tetap Jakarta/Bricolage. Jangan tambah Google Fonts.
const instrument = localFont({ src: '../public/fonts/instrument-sans-latin.woff2', weight: '400 700', display: 'swap', variable: '--font-instrument' });
const mono = JetBrains_Mono({ subsets: ['latin'], variable: '--font-mono' });
// Marketing fonts — dipakai lewat .marketing-scope di (marketing)/layout.tsx
const jakarta = Plus_Jakarta_Sans({ subsets: ['latin'], variable: '--font-jakarta' });
const bricolage = Bricolage_Grotesque({ subsets: ['latin'], variable: '--font-bricolage' });

// SEO-01 (12 Nov 2026): metadata publik = kebenaran produk, BUKAN hasil gate runtime.
// Sebelumnya generateMetadata() memanggil getPrelaunch() yang fail-closed: satu
// fetch status yang gagal/timeout — atau status "belum tersinkron" di API — membuat
// SELURUH situs yang tetap publik dan terindeks mendeskripsikan dirinya "sedang
// dalam persiapan". Itu klaim salah terhadap halaman yang bisa dibaca crawler dan
// calon pembeli, dan menekan CTR serta kutipan AI.
//
// Admission guard tidak berubah: ia mengatur AKSI (CTA, /signup, /onboarding) di
// body dan API, bukan keberadaan produk. Metadata tidak boleh jadi turunan gate
// fail-closed karena kegagalan sesaat akan menulis klaim permanen ke hasil pencarian.
//
// Canonical sengaja TIDAK dipasang di root: metadata layout diwariskan ke seluruh
// route, sehingga canonical global akan menunjuk setiap halaman ke beranda. Setiap
// halaman memasang canonical-nya sendiri (beranda di app/(marketing)/page.tsx).
export const metadata: Metadata = {
  // Fallback = domain produksi: build produksi tidak boleh menghasilkan localhost.
  metadataBase: new URL(siteUrl()),
  // SEO-EN-20261118 (keputusan pemilik): judul, deskripsi, dan kartu share berbahasa Inggris di
  // semua halaman, walau isi halaman tetap Indonesia (lihat docs/01 D-20, catatan SEO).
  title: 'Voice Now: AI Receptionist for WhatsApp Business',
  description:
    'An AI receptionist for calls and chats through the WhatsApp Business Platform. Connect your business number through Meta Embedded Signup.',
  applicationName: 'Voice Now',
  icons: {
    icon: '/brand/favicon-navy.png',
    apple: '/brand/favicon-navy.png',
  },
  openGraph: {
    type: 'website',
    ...SHARE_DEFAULTS,
    title: 'AI Receptionist for WhatsApp: Calls & Chats Answered 24/7',
    description:
      'Answer incoming calls and chats through the WhatsApp Business Platform. Connect through Meta Embedded Signup.',
  },
  twitter: {
    card: 'summary_large_image',
    title: 'AI Receptionist for WhatsApp: Calls & Chats Answered 24/7',
    description:
      'Answer incoming calls and chats through the WhatsApp Business Platform. Connect through Meta Embedded Signup.',
    images: ['/brand/logo-horizontal-navy.png'],
  },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Bahasa UI: cookie vn_locale → Accept-Language → id (lib/i18n/server-locale.ts).
  const [locale, choice] = await Promise.all([resolveServerLocale(), chosenLocale()]);
  const admissionClosed = await getPrelaunch();
  return (
    <html lang={locale} className={`${rubik.variable} ${instrument.variable} ${mono.variable} ${jakarta.variable} ${bricolage.variable}`}>
      <body className="min-h-screen font-sans antialiased">
        <Providers>
          <LocaleProvider initial={locale} initialChoice={choice}><PrelaunchStateProvider initial={admissionClosed}>
            {/* DEMO-V2: satu sesi panggilan demo untuk marketing + daftar (lihat provider). */}
            <CallSessionProvider>{children}</CallSessionProvider>
          </PrelaunchStateProvider></LocaleProvider>
        </Providers>
        {/* POSTHOG-01: analitik di instrumentation-client.ts; Vercel Web Analytics dihapus. */}
      </body>
    </html>
  );
}
