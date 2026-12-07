// Logo resmi VoiceNow — satu-satunya sumber render identitas brand di web.
// Aset: /brand/{logo-horizontal|symbol}-{navy|white}.png.
// tone 'navy' untuk latar terang (sidebar putih, halaman auth), 'white' untuk
// latar gelap (aside hijau login/signup).
type LogoProps = {
  variant?: 'horizontal' | 'symbol';
  tone?: 'navy' | 'white';
  className?: string;
};

export function Logo({ variant = 'horizontal', tone = 'navy', className }: LogoProps) {
  const src = variant === 'symbol' ? `/brand/symbol-${tone}.png` : `/brand/logo-horizontal-${tone}.png`;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={src} alt="Voice Now" className={className ?? 'h-7 w-auto object-contain'} />
  );
}
