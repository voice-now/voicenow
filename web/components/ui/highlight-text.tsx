'use client';

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { cn } from '@/lib/utils';

/**
 * Highlight Text (API dan perilaku mengikuti https://www.shadcn.io/text/highlight-text; sumber resminya
 * butuh login, jadi ditulis ulang untuk Tailwind v3 dan token HSL proyek ini).
 * Stabilo tumbuh 0% → 100% lewat keyframe `highlight-text` di globals.css. Tanpa JS, dengan
 * reduced motion, atau forced colors, stabilo tampil penuh/statis.
 */
export function HighlightText({
  text,
  delay = 0,
  duration = 1000,
  highlightColor = 'hsl(var(--primary) / 0.25)',
  trigger = 'mount',
  className,
}: {
  text: string;
  /** ms sebelum stabilo mulai. */
  delay?: number;
  /** ms untuk menyapu seluruh teks. */
  duration?: number;
  highlightColor?: string;
  /** 'view': animasi ditahan sampai frasa masuk layar. */
  trigger?: 'mount' | 'view';
  className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const [view, setView] = useState<'in' | 'out'>(trigger === 'view' ? 'out' : 'in');

  useEffect(() => {
    if (trigger !== 'view' || !ref.current) return;
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) {
        setView('in');
        io.disconnect();
      }
    });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [trigger]);

  return (
    <span ref={ref} className="group/highlight-text" data-slot="highlight-text" data-view={view}>
      <span
        data-slot="highlight-text-mark"
        dir="auto"
        style={
          {
            '--highlight-text-color': highlightColor,
            '--highlight-text-delay': `${delay}ms`,
            '--highlight-text-duration': `${duration}ms`,
          } as CSSProperties
        }
        className={cn(
          'animate-highlight-text -mx-[0.12em] whitespace-pre-line rounded-[0.2em] bg-[linear-gradient(var(--highlight-text-color),var(--highlight-text-color))] bg-[length:100%_100%] bg-left bg-no-repeat px-[0.12em] [box-decoration-break:clone] [-webkit-box-decoration-break:clone]',
          'motion-reduce:animate-none group-data-[view=out]/highlight-text:[animation-play-state:paused] [&:dir(rtl)]:bg-right [@media(forced-colors:active)]:bg-none [@media(scripting:none)]:animate-none',
          className,
        )}
      >
        {text}
      </span>
    </span>
  );
}
