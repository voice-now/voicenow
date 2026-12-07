import type { Metadata } from 'next';

/**
 * /signup bukan halaman untuk hasil pencarian: ia langkah akun, bukan konten.
 * noindex dipasang lewat meta robots (bukan Disallow di robots.txt) supaya
 * crawler tetap boleh membaca directive-nya.
 *
 * `?plan=trial` adalah parameter pemilihan paket, bukan URL kanonik berbeda —
 * karena itu canonical menunjuk /signup. Ini juga menutup laporan GSC
 * "Duplicate without user-selected canonical" untuk /signup dan /signup?plan=trial.
 */
export const metadata: Metadata = {
  title: 'Sign Up and Try Free for 7 Days · Voice Now',
  robots: { index: false, follow: false },
  alternates: { canonical: '/signup' },
};

export default function SignupLayout({ children }: { children: React.ReactNode }) {
  return children;
}
