'use client';
import { Button } from '@/components/ui/button';
import { useT } from '@/lib/i18n/use-t';

type WizardNavProps = {
  onBack?: () => void;
  backLabel?: string;
  nextLabel: string;
  onNext?: () => void;
  nextDisabled?: boolean;
  loading?: boolean;
  loadingLabel?: string;
  tertiary?: { label: string; onClick: () => void; disabled?: boolean; testId?: string } | null;
  nextTestId?: string;
};

export default function WizardNav({
  onBack,
  backLabel,
  nextLabel,
  onNext,
  nextDisabled,
  loading,
  loadingLabel,
  tertiary,
  nextTestId,
}: WizardNavProps) {
  const { t } = useT();
  const back = backLabel ?? t.common.actions.back;
  return (
    // Mobile: [Kembali][aksi utama mengisi sisa lebar, label boleh 2 baris], aksi tersier
    // di baris sendiri. Dulu grup kanan shrink-0 + whitespace-nowrap → label panjang
    // ("Bayar Rp 99.000 & terbitkan agen") terpotong keluar kartu di 375 px.
    // OPS-05 (21 Nov 2026): padding 24/32, radius bawah mengikuti token kartu (16),
    // dan safe-area iOS dipertahankan supaya CTA tidak menempel ke home indicator.
    // >=sm: static — kartu desktop memanjang dan CTA mengikuti alur konten; sticky
    // hanya di ponsel agar tombol utama tetap terjangkau tanpa menutupi field.
    <div className="sticky bottom-0 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-b-[var(--radius-card)] border-t bg-card px-6 py-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:static sm:flex-nowrap sm:px-8">
      {onBack ? (
        <Button type="button" variant="outline" onClick={onBack} disabled={loading} className="min-h-11 shrink-0">
          {back}
        </Button>
      ) : null}
      {tertiary ? (
        <Button
          type="button"
          variant="link"
          data-testid={tertiary.testId}
          onClick={tertiary.onClick}
          disabled={tertiary.disabled || loading}
          className="order-last h-auto basis-full whitespace-normal px-2 py-1 leading-tight sm:order-none sm:ml-auto sm:basis-auto"
        >
          {tertiary.label}
        </Button>
      ) : null}
      <Button
        type="button"
        data-testid={nextTestId}
        onClick={onNext}
        disabled={nextDisabled || loading}
        loading={loading}
        // RUX-V7: tombol utama saat NONAKTIF harus tetap terbaca sebagai tombol.
        // Sebelumnya warisan `disabled:opacity-50` + token primary membuat label abu
        // jatuh di atas hijau — di ponsel terbaca seperti tombol yang hilang.
        // OPS-05: keadaan nonaktif memakai token Operational (teal 10% + teks teal
        // tua, kontras ≈4,8:1), bukan emerald yang sudah tidak dipakai scope ini.
        className={`h-auto min-h-11 min-w-0 flex-1 whitespace-normal py-2 leading-tight disabled:border disabled:border-primary/25 disabled:bg-primary/10 disabled:text-primary disabled:opacity-100 sm:min-w-[160px] sm:flex-none ${tertiary ? '' : 'sm:ml-auto'}`}
      >
        {loading && loadingLabel ? loadingLabel : nextLabel}
      </Button>
    </div>
  );
}
