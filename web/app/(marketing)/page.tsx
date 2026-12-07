import type { Metadata } from 'next';
import LandingView from '@/components/marketing/landing-view';

// Beranda = satu-satunya route marketing yang belum punya canonical: halamannya
// client component, jadi metadata-nya dulu hanya diwarisi dari root layout.
// Pembungkus server ini memberi canonical eksplisit tanpa menyentuh UI.
export const metadata: Metadata = {
  alternates: { canonical: '/' },
};

export default function HomePage() {
  return <LandingView />;
}
