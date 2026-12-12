import type { CSSProperties } from 'react';
import { cn } from '@/lib/utils';

/**
 * Latar gelombang hijau onboarding (K17/D-D).
 *
 * Tiga lapis gelombang SVG di bagian bawah, di belakang kartu: accent teal muda,
 * teal tengah setengah transparan, lalu teal kuat Operational. Warna diambil dari
 * token via CSS; tidak ada animasi, dan bentuknya tetap terjaga di ponsel karena
 * `preserveAspectRatio="xMidYMax slice"`.
 *
 * Murni dekoratif: `aria-hidden` dan tidak menangkap klik.
 */
export function StartWaves({
  className,
  style,
}: {
  className?: string;
  style?: CSSProperties;
} = {}) {
  return (
    <div className={cn('start-waves', className)} style={style} aria-hidden="true">
      <svg
        className="start-waves__layer start-waves__layer--back"
        viewBox="0 0 1440 420"
        preserveAspectRatio="xMidYMax slice"
        focusable="false"
      >
        <path
          d="M0 232c120-36 240-52 360-40s240 60 360 68 240-20 360-52 240-40 360-12v224H0Z"
          fill="hsl(var(--accent, 131 44% 95%))"
        />
      </svg>
      <svg
        className="start-waves__layer start-waves__layer--mid"
        viewBox="0 0 1440 420"
        preserveAspectRatio="xMidYMax slice"
        focusable="false"
      >
        <path
          d="M0 296c160-52 300-58 440-30s260 74 400 66 300-64 440-76 160-6 160-6v170H0Z"
          fill="hsl(var(--brand, 150 74% 29%) / 0.24)"
        />
      </svg>
      <svg
        className="start-waves__layer start-waves__layer--front"
        viewBox="0 0 1440 420"
        preserveAspectRatio="xMidYMax slice"
        focusable="false"
      >
        <path
          d="M0 358c180-46 340-30 520 6s280 44 460 22 300-46 460-28v62H0Z"
          fill="hsl(var(--brand-strong))"
        />
      </svg>
    </div>
  );
}
