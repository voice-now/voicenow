import AetherRibbonMesh from '@/components/ui/aether-ribbon-mesh';
import { StartWaves } from '@/components/start/start-waves';
import { cn } from '@/lib/utils';

/**
 * Decorative surface behind /login and /signup (first-run and claimed).
 *
 * Four static layers, back to front: a low-alpha teal wash, a 22 px dot grid
 * that only shows in the gutters, a ribbon band across the top, and the
 * onboarding waves pinned to the bottom. The whole stack is one `aria-hidden`,
 * `pointer-events-none` box behind the page content; nothing here is
 * interactive, and the ribbon's canvas falls back to a single painted frame
 * under `prefers-reduced-motion: reduce`.
 *
 * The wash and dot grid use the locked zinc/teal tokens, so the backdrop is
 * still one system with DESIGN.md; the ribbon is the one intentionally
 * recoloured canvas component (VoiceNow teal instead of the old forest green).
 */
export function AuthBackdrop({ className }: { className?: string }) {
  const dotMask =
    'radial-gradient(ellipse 58% 62% at 50% 45%, transparent 0%, transparent 24%, black 68%, black 100%)';

  return (
    <div
      aria-hidden
      data-auth-backdrop=""
      className={cn(
        'pointer-events-none absolute inset-0 -z-10 overflow-hidden',
        className,
      )}
    >
      {/* 1. Teal wash: a calm centre, two very low-alpha pools at the corners. */}
      <div
        className="absolute inset-0"
        style={{
          backgroundImage:
            'radial-gradient(ellipse 62% 58% at 82% 6%, hsl(var(--primary) / 0.14), transparent 60%), radial-gradient(ellipse 58% 52% at 14% 94%, hsl(var(--primary) / 0.08), transparent 60%)',
        }}
      />

      {/* 2. Dot grid: visible in the gutters, masked away under the copy and card. */}
      <div
        className="absolute inset-0 opacity-[0.55]"
        style={{
          backgroundImage: 'radial-gradient(hsl(var(--border)) 1px, transparent 1px)',
          backgroundSize: '22px 22px',
          maskImage: dotMask,
          WebkitMaskImage: dotMask,
        }}
      />

      {/* 3. Ribbon band across the top, faded out before its bottom edge. */}
      <div
        className="absolute inset-x-0 top-0 h-[320px] opacity-30"
        style={{
          maskImage: 'linear-gradient(to bottom, black 0%, black 48%, transparent 100%)',
          WebkitMaskImage: 'linear-gradient(to bottom, black 0%, black 48%, transparent 100%)',
        }}
      >
        <AetherRibbonMesh className="h-full w-full bg-transparent [&>canvas]:opacity-100">
          <span />
        </AetherRibbonMesh>
      </div>

      {/* 4. Waves pinned to the bottom, fading in from their top edge and
          tapering before the page edge so the existing footnote keeps its
          contrast instead of sitting on the darkest wave. */}
      <div
        className="absolute inset-x-0 bottom-0 h-[26vh] opacity-50 md:h-[34vh]"
        style={{
          maskImage: 'linear-gradient(to bottom, transparent 0%, black 42%, black 72%, transparent 88%)',
          WebkitMaskImage: 'linear-gradient(to bottom, transparent 0%, black 42%, black 72%, transparent 88%)',
        }}
      >
        <StartWaves
          className="w-full"
          style={{ position: 'absolute', inset: 0, height: '100%' }}
        />
      </div>
    </div>
  );
}

/**
 * The previous aurora backdrop, kept for the auth routes that were not part of
 * the first-run redesign (onboarding and the password screens). Same tokens and
 * drift animation as before; new auth screens use `AuthBackdrop` above.
 */
export function AuthAuroraBackdrop({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={cn('pointer-events-none absolute inset-0 overflow-hidden', className)}
    >
      <div className="auth-aurora-grid absolute inset-0" />
      <div className="animate-aurora-1 absolute -left-[12%] -top-[18%] h-[60%] w-[55%] rounded-full bg-[hsl(var(--primary))] opacity-[0.12] blur-[90px]" />
      <div className="animate-aurora-2 absolute -right-[14%] top-[8%] h-[55%] w-[50%] rounded-full bg-[hsl(var(--primary))] opacity-[0.08] blur-[90px]" />
      <div className="animate-aurora-1 absolute -bottom-[22%] left-[10%] h-[45%] w-[60%] rounded-full bg-[hsl(var(--info))] opacity-[0.06] blur-[90px] [animation-direction:alternate-reverse] [animation-duration:24s]" />
    </div>
  );
}
