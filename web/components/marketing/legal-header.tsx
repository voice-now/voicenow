import Link from 'next/link';
import { Logo } from '@/components/brand/logo';

/**
 * Header minimal halaman legal (privacy/terms/security/support) — logo brand
 * + tautan beranda, supaya halaman tidak terbuka tanpa identitas VoiceNow.
 */
export function LegalHeader() {
  return (
    <div className="mb-10 flex items-center justify-between gap-4">
      <Link href="/" aria-label="VoiceNow — kembali ke beranda">
        <Logo className="h-7 w-auto object-contain" />
      </Link>
      <Link href="/" className="shrink-0 text-sm text-muted-foreground hover:text-foreground transition-colors">
        ← Beranda
      </Link>
    </div>
  );
}
