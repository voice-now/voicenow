import type { Metadata } from 'next';
import localFont from 'next/font/local';
import { JetBrains_Mono, Plus_Jakarta_Sans, Bricolage_Grotesque } from 'next/font/google';
import './globals.css';
import { Providers } from '@/components/providers';
import { LocaleProvider } from '@/lib/i18n/locale-context';
import { chosenLocale, resolveServerLocale } from '@/lib/i18n/server-locale';
import { siteUrl } from '@/lib/site-url';
import { PrelaunchStateProvider } from '@/components/prelaunch-state';
import { CallSessionProvider } from '@/components/marketing/call-session-provider';
import { runtimeEnvOverrides, runtimeEnvScript } from '@/lib/runtime-env.server';
import { TOKEN_LINK_CAPTURE_SCRIPT } from '@/lib/whatsapp-token-link';

const rubik = localFont({ src: '../public/fonts/rubik-latin.woff2', weight: '300 900', display: 'swap', variable: '--font-rubik' });
// OPS-01 (21 Nov 2026): Instrument Sans lokal untuk tema Operational. Hanya
// dipakai lewat scope .vn-console/.vn-onboard di globals.css; admin tetap
// Rubik dan marketing tetap Jakarta/Bricolage. Jangan tambah Google Fonts.
const instrument = localFont({ src: '../public/fonts/instrument-sans-latin.woff2', weight: '400 700', display: 'swap', variable: '--font-instrument' });
const mono = JetBrains_Mono({ subsets: ['latin'], variable: '--font-mono' });
// Brand faces, exposed as the `brand` family in tailwind.config.ts. The app's
// own chrome is Rubik (`sans`); these stay opt-in for brand surfaces that use
// `font-brand` — the demo-call widget and the placeholder screen still render
// inside `.marketing-scope`.
const jakarta = Plus_Jakarta_Sans({ subsets: ['latin'], variable: '--font-jakarta' });
const bricolage = Bricolage_Grotesque({ subsets: ['latin'], variable: '--font-bricolage' });

// App-only build: this deployment is the product, not the public site. Metadata
// describes the dashboard that is actually served here and marks the whole
// origin `noindex`; the marketing pages (features, pricing questions, legal
// documents) live on the project site and are no longer routes in this repo.
//
// `metadataBase` still matters: the auth flow builds absolute callback URLs from
// it, so a deployment must set NEXT_PUBLIC_SITE_URL instead of shipping the
// localhost fallback.
export const metadata: Metadata = {
  metadataBase: new URL(siteUrl()),
  title: 'Voice Now',
  description:
    'Self-hosted AI receptionist for WhatsApp: chats, voice notes and a shared human inbox, running on your own infrastructure with your own model providers.',
  applicationName: 'Voice Now',
  // Nothing behind this origin is meant for search results.
  robots: { index: false, follow: false },
  icons: {
    icon: '/brand/favicon-navy.png',
    apple: '/brand/favicon-navy.png',
  },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // UI language: vn_locale cookie → Accept-Language → en (lib/i18n/server-locale.ts).
  const [locale, choice] = await Promise.all([resolveServerLocale(), chosenLocale()]);
  // Endpoints the browser must use: read per request from this container, so a
  // port change in `.env` takes effect on restart instead of needing a rebuild.
  const runtimeEnv = runtimeEnvScript(runtimeEnvOverrides());
  return (
    <html lang={locale} className={`${rubik.variable} ${instrument.variable} ${mono.variable} ${jakarta.variable} ${bricolage.variable}`}>
      <body className="min-h-screen font-sans antialiased">
        <script id="runtime-env" dangerouslySetInnerHTML={{ __html: runtimeEnv }} />
        {/* BUG-1: capture a one-time #vnl_... link before Next's router can
            replace the history entry. This raw inline script is emitted by the
            root layout itself (not through the RSC/script loader), so it runs
            during the initial HTML parse. */}
        <script
          id="vnl-link-capture"
          dangerouslySetInnerHTML={{ __html: TOKEN_LINK_CAPTURE_SCRIPT }}
        />
        <Providers>
          <LocaleProvider initial={locale} initialChoice={choice}><PrelaunchStateProvider>
            {/* DEMO-V2: satu sesi panggilan demo untuk marketing + daftar (lihat provider). */}
            <CallSessionProvider>{children}</CallSessionProvider>
          </PrelaunchStateProvider></LocaleProvider>
        </Providers>
        {/* POSTHOG-01: analitik di instrumentation-client.ts; Vercel Web Analytics dihapus. */}
      </body>
    </html>
  );
}
