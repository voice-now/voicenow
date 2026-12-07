'use client';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { TriangleAlert } from 'lucide-react';

/**
 * FORM-UX 1 Nov 2026 — pola validasi tunggal aplikasi: tombol utama aktif,
 * klik memicu validasi semua field, error per field + ringkasan + fokus ke
 * field pertama yang salah. Dipakai onboarding, settings, admin, auth.
 */

/** Pesan error di bawah satu field. Pasangkan dengan aria-invalid + aria-describedby di input. */
export function FieldError({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <p id={id} role="alert" className="flex items-start gap-1.5 text-sm text-destructive">
      <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

/** Fokus field pertama yang invalid; abaikan id yang tidak ditemukan. */
export function focusFirstField(ids: string[]): void {
  for (const id of ids) {
    const el = document.getElementById(id);
    if (el) {
      el.focus();
      el.scrollIntoView({ block: 'center', behavior: 'smooth' });
      return;
    }
  }
}

/**
 * Ringkasan error untuk form multi-field: "N field wajib belum diisi" + daftar
 * field yang bisa diklik untuk melompat. GOV.UK-style — user tahu total apa
 * yang kurang tanpa memindai seluruh form.
 */
export function ErrorSummary({
  heading,
  items,
  className = '',
}: {
  heading: string;
  items: { id: string; label: string }[];
  className?: string;
}) {
  if (items.length === 0) return null;
  return (
    <Alert variant="destructive" className={className} data-testid="form-error-summary">
      <TriangleAlert className="h-4 w-4" aria-hidden />
      <AlertTitle>{heading}</AlertTitle>
      <AlertDescription>
        <ul className="mt-1 list-disc space-y-0.5 pl-4">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className="underline underline-offset-2 hover:no-underline"
                onClick={() => focusFirstField([item.id])}
              >
                {item.label}
              </button>
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}
