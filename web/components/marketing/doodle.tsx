'use client';

import Image from 'next/image';
import { useState } from 'react';
import { cn } from '@/lib/utils';

export type MarketingDoodleKind = 'connect' | 'knowledge' | 'active' | 'cta';

const MARKETING_DOODLES: Record<MarketingDoodleKind, { src: string; width: number; height: number }> = {
  connect: {
    src: '/images/blush-marketing-connect.png',
    width: 270,
    height: 400,
  },
  knowledge: {
    src: '/images/blush-marketing-knowledge.png',
    width: 176,
    height: 400,
  },
  active: {
    src: '/images/blush-marketing-active.png',
    width: 261,
    height: 400,
  },
  cta: {
    src: '/images/blush-marketing-cta.png',
    width: 340,
    height: 400,
  },
};

/**
 * Ilustrasi Blush Design (`Croods` berbaju `#0F766E` teal dan `Hands - Phone`),
 * ekspor resmi Small PNG lokal yang diselaraskan ke palet Operational 24.
 * Selalu dekoratif (`alt=""`) karena konteks dibawa oleh teks dan status nyata di sekitarnya.
 */
export function MarketingDoodle({
  kind,
  className,
  sizes = '(min-width: 768px) 240px, 160px',
  priority = false,
}: {
  kind: MarketingDoodleKind;
  className?: string;
  sizes?: string;
  priority?: boolean;
}) {
  const art = MARKETING_DOODLES[kind];
  const [loaded, setLoaded] = useState(false);

  return (
    <Image
      data-illustration={kind}
      src={art.src}
      width={art.width}
      height={art.height}
      alt=""
      unoptimized
      priority={priority}
      sizes={sizes}
      onLoad={() => setLoaded(true)}
      style={{ aspectRatio: `${art.width} / ${art.height}` }}
      className={cn(
        'block h-auto max-w-full select-none object-contain',
        loaded && 'vn-illustration-enter',
        className,
      )}
    />
  );
}
