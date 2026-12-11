import type { Metadata } from 'next';

/**
 * /signup bukan halaman untuk hasil pencarian: ia langkah akun, bukan konten.
 * noindex dipasang lewat meta robots (bukan Disallow di robots.txt) supaya
 * crawler tetap boleh membaca directive-nya.
 *
 * Query string apa pun (mis. parameter kampanye lama) bukan URL kanonik
 * berbeda — karena itu canonical selalu menunjuk /signup. Ini juga menutup
 * laporan GSC "Duplicate without user-selected canonical".
 */
export const metadata: Metadata = {
  title: 'Create Your Account · Voice Now',
  robots: { index: false, follow: false },
  alternates: { canonical: '/signup' },
};

export default function SignupLayout({ children }: { children: React.ReactNode }) {
  return children;
}
