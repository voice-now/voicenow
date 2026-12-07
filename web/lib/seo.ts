import type { Metadata } from 'next';

/**
 * SEO-EN-20261118: satu sumber kartu share (Google, WhatsApp, sosial media) berbahasa
 * Inggris. Next.js mengganti `openGraph`/`twitter` milik root layout SECARA UTUH bila halaman
 * memasangnya sendiri, jadi gambar, nama situs, dan locale wajib ikut di setiap halaman;
 * tanpa ini link halaman tampil di WhatsApp tanpa gambar.
 */
const SHARE_IMAGE = '/brand/logo-horizontal-navy.png';
export const SHARE_DEFAULTS = { siteName: 'Voice Now', locale: 'en_US', images: [SHARE_IMAGE] };

export function pageMeta({ title, description, path, type = 'website' }: {
  title: string;
  description: string;
  path: string;
  type?: 'website' | 'article';
}): Metadata {
  return {
    title,
    description,
    alternates: { canonical: path },
    openGraph: { type, ...SHARE_DEFAULTS, title, description, url: path },
    twitter: { card: 'summary_large_image', title, description, images: [SHARE_IMAGE] },
  };
}
