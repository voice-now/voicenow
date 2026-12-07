'use client';
import { usePathname } from 'next/navigation';
import { AntdRegistry } from '@ant-design/nextjs-registry';
import { ConsoleTheme } from '@/components/antd/console-theme';
import { AuthBackdrop } from '@/components/auth/auth-backdrop';
import { FloatingCallWidget } from '@/components/marketing/floating-call-widget';

// INT-12: /login & /signup memakai split panel full-bleed (panel hijau + form).
// /onboarding memakai kartu wizard LEBAR bertingkat (responsif: max-w-md →
// xl:max-w-4xl — kartu sempit di layar besar menyisakan ruang kosong besar dan
// memaksa scroll; perluasan 18 Sep). Route (auth) lain (forgot/reset password)
// tetap memakai wrapper tengah max-w-md lama.
// LocaleProvider ada di root layout — tidak dipasang ulang di sini.
const SPLIT_AUTH_PATHS = ['/login', '/signup'];
const WIDE_AUTH_PATHS = ['/onboarding', '/start', '/start/consent', '/start/template', '/start/voice', '/start/preview'];

// DEMO-V2: agen demo boleh membuka /signup tanpa memutus panggilan — kontrol
// bisu/tutup tetap ada selama panggilan hidup (widget hanya tampil saat live).
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <AntdRegistry>
      <ConsoleTheme>
        <AuthFrame>{children}</AuthFrame>
        <FloatingCallWidget liveOnly />
      </ConsoleTheme>
    </AntdRegistry>
  );
}

function AuthFrame({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isSplit = pathname != null && SPLIT_AUTH_PATHS.includes(pathname);
  const isWide = pathname != null && WIDE_AUTH_PATHS.includes(pathname);
  const isStartFlow = pathname != null && (pathname === '/start' || pathname.startsWith('/start/'));
  // Alur Mulai memakai kanvas dua kolom penuh seperti prototype AuthShell, bukan
  // kartu max-w-4xl dengan backdrop. Token .vn-onboard tetap berlaku.
  if (isStartFlow) return <div className="vn-onboard">{children}</div>;
  if (isSplit) return <div className="vn-onboard min-h-dvh bg-background">{children}</div>;
  if (isWide) {
    return (
      <div
        // RUX-V5: overflow-clip (bukan overflow-hidden). overflow-hidden menjadikan
        // elemen ini scroll container sehingga `position: sticky` pada WizardNav tidak
        // pernah menempel — tombol aksi langkah 5 jatuh di bawah lipatan di ponsel.
        // overflow-clip memotong tanpa membuat scroll container; AuthBackdrop sudah
        // mengurung dirinya sendiri lewat overflow-hidden di dalamnya.
        // OPS-05 (21 Nov 2026): min-h-dvh (bukan 100vh) supaya tinggi mengikuti
        // viewport ponsel yang sebenarnya; items-start di layar sempit agar kartu
        // yang lebih tinggi dari viewport tidak terpotong di atas saat digulir.
        className="vn-onboard relative min-h-dvh flex items-start justify-center overflow-clip bg-background px-4 py-6 sm:items-center sm:px-6 sm:py-8 lg:py-6"
      >
        <AuthBackdrop />
        <div className="relative z-10 w-full max-w-md sm:max-w-xl lg:max-w-3xl xl:max-w-4xl">{children}</div>
      </div>
    );
  }
  return (
    <div className="vn-onboard relative min-h-screen flex items-center justify-center overflow-hidden bg-background px-4 py-12">
      <AuthBackdrop />
      <div className="relative z-10 w-full max-w-md">{children}</div>
    </div>
  );
}
