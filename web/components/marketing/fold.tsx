import { ChevronDown } from 'lucide-react';

/**
 * Native <details>: rincian tetap ada di HTML (crawler, tanpa JS) tetapi baru tampil saat
 * diminta. Dipakai halaman bantuan/keamanan agar layar pertama hanya berisi judul-judul.
 */
export function Fold({ title, lang, children }: { title: string; lang?: string; children: React.ReactNode }) {
  return (
    <details lang={lang} className="group rounded-xl border border-border/60 bg-card">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
        {title}
        <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-muted-foreground transition-transform group-open:rotate-180 motion-reduce:transition-none" />
      </summary>
      <div className="space-y-3 px-4 pb-4 text-sm leading-relaxed text-muted-foreground">{children}</div>
    </details>
  );
}
