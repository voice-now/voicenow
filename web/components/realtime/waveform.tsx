'use client';

import { useEffect, useRef } from 'react';
import { cn } from '@/lib/utils';

export function Waveform({
  canvasRef,
  audioLevel,
  isMuted,
  state,
  className,
}: {
  canvasRef: React.RefObject<HTMLCanvasElement>;
  audioLevel: number;
  isMuted: boolean;
  state: string;
  className?: string;
}) {
  // Visualizer is driven by useCallSession tick (canvasRef shared)
  // This wrapper just handles dpr resize and reduced-motion
  const wrapperRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const wrapper = wrapperRef.current;
    if (!canvas || !wrapper) return;
    const ro = new ResizeObserver(() => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = wrapper.getBoundingClientRect();
      canvas.width = Math.floor(rect.width * dpr);
      canvas.height = Math.floor(60 * dpr);
      canvas.style.width = `${rect.width}px`;
      canvas.style.height = `60px`;
      const ctx = canvas.getContext('2d');
      if (ctx) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    });
    ro.observe(wrapper);
    return () => ro.disconnect();
  }, [canvasRef]);

  return (
    <div ref={wrapperRef} className={cn('relative w-full', className)}>
      <canvas ref={canvasRef} className="w-full h-[60px] rounded bg-muted border border-border block" />
      {state === 'connected' && (
        <div className="mt-2 flex items-center gap-2">
          <span className="text-xs text-muted-foreground">mic</span>
          <div className="flex-1 h-2 bg-muted rounded overflow-hidden">
            {/* DESIGN.md §1: animate transform, never width. */}
            <div
              className="h-full w-full origin-left bg-primary transition-transform duration-75 motion-reduce:transition-none"
              style={{ transform: `scaleX(${isMuted ? 0 : Math.min(1, Math.max(0, audioLevel))})` }}
            />
          </div>
          <span className="text-xs text-muted-foreground tabular-nums">{isMuted ? 'muted' : `${Math.round(audioLevel * 100)}%`}</span>
        </div>
      )}
    </div>
  );
}
