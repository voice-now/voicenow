'use client';

import Link from 'next/link';
import { CloudOff, LoaderCircle, SearchX, ShieldAlert } from 'lucide-react';

// UI-A01 — pola state admin yang jujur: loading vs kosong vs forbidden-403 vs
// gagal-network/503. Setiap status selalu punya teks + ikon (docs/16 §5).
// Bukan mock: dipakai shell (layout) dan halaman admin berikutnya (A08/A09).

export function AdminLoadingState({ label = 'Memuat…' }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="vn-state-card flex min-h-[40vh] w-full items-center justify-center">
      <div className="flex flex-col items-center gap-3">
        <LoaderCircle className="h-8 w-8 animate-spin text-muted-foreground" aria-hidden />
        <p className="text-sm text-muted-foreground">{label}</p>
      </div>
    </div>
  );
}

export function AdminForbiddenState() {
  return (
    <div className="vn-state-card flex min-h-[40vh] items-center justify-center p-6">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 text-card-foreground shadow">
        <p className="flex items-center gap-2 font-medium">
          <ShieldAlert className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden />
          Khusus admin
        </p>
        <p className="mt-1 text-sm text-muted-foreground">
          Anda tidak memiliki akses ke halaman ini. Silakan masuk dengan akun admin.
        </p>
        <Link
          href="/login"
          className="mt-4 inline-flex min-h-[44px] items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground"
        >
          Masuk
        </Link>
      </div>
    </div>
  );
}

export function AdminFailureState({ detail, onRetry }: { detail?: string; onRetry?: () => void }) {
  return (
    <div className="vn-state-card flex min-h-[40vh] items-center justify-center p-6">
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 text-card-foreground shadow">
        <p className="flex items-center gap-2 font-medium">
          <CloudOff className="h-5 w-5 shrink-0 text-muted-foreground" aria-hidden />
          Layanan tidak dapat dihubungi
        </p>
        <p className="mt-1 text-sm text-muted-foreground">
          Gagal memuat karena jaringan atau server (bukan soal izin akses). Periksa koneksi lalu coba lagi.
        </p>
        {detail ? (
          <p className="mt-2 max-w-full overflow-hidden text-ellipsis whitespace-nowrap font-mono text-xs text-muted-foreground" title={detail}>
            {detail}
          </p>
        ) : null}
        <div className="mt-4 flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onRetry ?? (() => window.location.reload())}
            className="inline-flex min-h-[44px] items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground"
          >
            Coba lagi
          </button>
          <Link
            href="/login"
            className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-border bg-background px-4 text-sm font-medium"
          >
            Masuk
          </Link>
        </div>
      </div>
    </div>
  );
}

export function AdminEmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="vn-state-card flex flex-col items-center gap-2 py-10 text-center" role="status">
      <span className="grid h-11 w-11 place-items-center rounded-xl bg-secondary text-muted-foreground">
        <SearchX className="h-5 w-5" aria-hidden />
      </span>
      <p className="text-sm font-medium">{title}</p>
      {hint ? <p className="max-w-[360px] text-xs leading-relaxed text-muted-foreground">{hint}</p> : null}
    </div>
  );
}
