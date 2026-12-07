import type { Metadata } from 'next';

/** Halaman masuk akun: noindex via meta robots agar directive-nya terbaca crawler. */
export const metadata: Metadata = {
  title: 'Sign In · Voice Now',
  robots: { index: false, follow: false },
  alternates: { canonical: '/login' },
};

export default function LoginLayout({ children }: { children: React.ReactNode }) {
  return children;
}
