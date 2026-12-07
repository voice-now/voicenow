'use client';

import Image from 'next/image';
import Link from 'next/link';
import { type ReactNode, useState } from 'react';
import { cn } from '@/lib/utils';

/**
 * Keadaan kosong, onboarding, dan error console (OPS-24).
 *
 * Dua panel ringkas berdampingan: panel ilustrasi (Blush.design, aset lokal di
 * `public/images/`) dan panel tindakan. Ilustrasi tidak pernah menandakan
 * keberhasilan; ia hanya menemani kalimat keadaan yang berasal dari sistem.
 * Progress ring 64 hanya muncul bila ada angka nyata untuk diisi.
 */
export type ConsoleStateKind = 'onboarding' | 'empty' | 'voice';
export type ConsoleIllustrationKind = ConsoleStateKind | 'connect' | 'start' | 'requests' | 'requests-waiting' | 'analytics';

export const CONSOLE_ILLUSTRATIONS: Record<ConsoleIllustrationKind, { src: string; width: number; height: number; alt: string; motionSrc?: string }> = {
  onboarding: {
    src: '/images/blush-onboarding.png',
    width: 283,
    height: 400,
    alt: 'Ilustrasi langkah penyiapan agen',
  },
  empty: {
    src: '/images/blush-empty.png',
    width: 306,
    height: 400,
    alt: 'Ilustrasi kotak masuk yang masih kosong',
  },
  voice: {
    src: '/images/blush-voice.png',
    width: 271,
    height: 400,
    alt: 'Ilustrasi panggilan suara',
  },
  connect: {
    src: '/images/blush-connect-phone.png',
    width: 266,
    height: 400,
    alt: '',
  },
  start: {
    src: '/images/blush-start-unboxing.png',
    width: 238,
    height: 400,
    alt: '',
  },
  requests: {
    src: '/images/blush-requests-waiting.png',
    width: 216,
    height: 400,
    alt: '',
  },
  'requests-waiting': {
    src: '/images/blush-requests-coffee.png',
    width: 298,
    height: 400,
    alt: '',
  },
  analytics: {
    src: '/images/blush-analytics-reading.png',
    width: 216,
    height: 400,
    alt: '',
  },
};

export function ConsoleIllustration({ kind, className, animate = false, sizes = '(min-width: 640px) 160px, 128px' }: {
  kind: ConsoleIllustrationKind;
  className?: string;
  animate?: boolean;
  sizes?: string;
}) {
  const art = CONSOLE_ILLUSTRATIONS[kind];
  const [loadedSrc, setLoadedSrc] = useState<string | null>(null);
  const [connectFailed, setConnectFailed] = useState(false);
  const [motionFailed, setMotionFailed] = useState(false);
  const source = kind === 'connect' && connectFailed ? CONSOLE_ILLUSTRATIONS.onboarding : art;
  const animatedSource = animate && !motionFailed ? art.motionSrc : undefined;
  const animateEntrance = animate && !art.motionSrc;

  const image = (
    <Image
      key={source.src}
      data-illustration={kind}
      src={source.src}
      width={art.width}
      height={art.height}
      alt=""
      sizes={sizes}
      unoptimized={source.width <= 400}
      onLoad={animateEntrance ? () => setLoadedSrc(source.src) : undefined}
      onError={animatedSource ? () => setMotionFailed(true)
        : kind === 'connect' && !connectFailed ? () => setConnectFailed(true) : undefined}
      style={{ aspectRatio: `${art.width} / ${art.height}` }}
      className={cn('block h-auto w-24 max-w-full shrink-0 object-contain sm:w-28',
        animateEntrance && loadedSrc === source.src && 'vn-illustration-enter', className)}
    />
  );

  return animatedSource ? (
    <picture className="contents">
      <source media="(prefers-reduced-motion: no-preference)" srcSet={animatedSource} type="image/gif" />
      {image}
    </picture>
  ) : image;
}

export function ConsoleEmptyIllustration({ kind, className }: {
  kind: 'empty' | 'voice';
  className?: string;
}) {
  return <ConsoleIllustration kind={kind} className={className} />;
}

export type ConsoleStateAction = { label: string; href?: string; onClick?: () => void };

export function ConsoleState({
  kind,
  title,
  body,
  primary,
  secondary,
  progress,
  testId,
}: {
  kind: ConsoleStateKind;
  title: string;
  body: string;
  primary?: ConsoleStateAction;
  secondary?: ConsoleStateAction;
  /** 0..100. Hanya dikirim bila progres berasal dari data nyata. */
  progress?: { done: number; total: number; label: string } | null;
  testId?: string;
}) {
  const art = CONSOLE_ILLUSTRATIONS[kind];
  const ring = progress && progress.total > 0 ? Math.round((progress.done / progress.total) * 100) : null;
  return (
    <div className="grid-2" data-testid={testId}>
      <section className="panel">
        <div className="empty-state">
          <Image
            src={art.src}
            width={art.width}
            height={art.height}
            alt={art.alt}
            className="empty-state__illus"
            sizes="(max-width: 900px) 90vw, 420px"
          />
          <h2 className="empty-state__title">{title}</h2>
          <p className="empty-state__desc">{body}</p>
        </div>
      </section>

      <section className="panel">
        <div className="empty-state">
          {ring != null && progress ? (
            <ProgressRing value={ring} label={progress.label} />
          ) : null}
          <ActionRow action={primary} variant="primary" />
          <ActionRow action={secondary} variant="quiet" />
        </div>
      </section>
    </div>
  );
}

function ActionRow({ action, variant }: { action?: ConsoleStateAction; variant: 'primary' | 'quiet' }) {
  if (!action) return null;
  const className = variant === 'primary' ? 'btn btn--primary' : 'btn btn--quiet';
  return action.href ? (
    <Link href={action.href} className={className}>{action.label}</Link>
  ) : (
    <button type="button" className={className} onClick={action.onClick}>{action.label}</button>
  );
}

export function ProgressRing({ value, label }: { value: number; label: string }) {
  const size = 64;
  const stroke = 6;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const clamped = Math.min(100, Math.max(0, value));
  const dash = (clamped / 100) * circumference;
  return (
    <div className="donut" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="hsl(var(--secondary))"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="hsl(var(--primary))"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${dash} ${circumference - dash}`}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <span className="donut__value" style={{ fontSize: 'var(--text-sm)' }} aria-hidden>
        {clamped}%
      </span>
    </div>
  );
}

/** Kerangka muat untuk ringkasan: strip KPI + dua panel, bukan satu spinner. */
export function ConsoleSkeleton({ label, rows = 4 }: { label: string; rows?: number }) {
  return (
    <div className="space-y-4" role="status" aria-label={label} aria-busy="true">
      <div className="kpi-strip" aria-hidden>
        {Array.from({ length: rows }).map((_, index) => (
          <div className="kpi" key={index}>
            <span className="skeleton skeleton--text" style={{ width: '60%' }} />
            <span className="skeleton skeleton--text" style={{ width: '40%', height: 20 }} />
          </div>
        ))}
      </div>
      <div className="grid-split" aria-hidden>
        <div className="panel">
          <div className="panel-head"><span className="skeleton skeleton--text" style={{ width: 160 }} /></div>
          <div className="panel-pad space-y-2">
            {Array.from({ length: 3 }).map((_, index) => (
              <span className="skeleton skeleton--row" key={index} style={{ display: 'block' }} />
            ))}
          </div>
        </div>
        <div className="panel">
          <div className="panel-head"><span className="skeleton skeleton--text" style={{ width: 120 }} /></div>
          <div className="panel-pad space-y-2">
            <span className="skeleton skeleton--block" style={{ display: 'block' }} />
            <span className="skeleton skeleton--row" style={{ display: 'block' }} />
          </div>
        </div>
      </div>
      <span className="sr-only">{label}</span>
    </div>
  );
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return <p className="text-xs font-medium text-muted-foreground">{children}</p>;
}
