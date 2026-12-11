import { cn } from '@/lib/utils';

/**
 * The first-run step line: where this screen sits in the account → business →
 * WhatsApp flow. It is navigation, not fine print, so it reads at full
 * foreground contrast with the step number weighted above the trail, and it
 * starts on the same grid edge as the heading it sits under.
 *
 * The trail copy is short enough to stay on one line inside the auth gutters
 * at 390 px; the flex fallback only exists for viewports below that.
 */
export function AuthStepLine({
  label,
  trail,
  className,
}: {
  label: string;
  trail: string;
  className?: string;
}) {
  return (
    <p
      data-testid="auth-step-line"
      className={cn(
        'flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm font-medium leading-snug text-foreground',
        className,
      )}
    >
      <span className="font-semibold tracking-tight">{label}</span>{' '}
      <span aria-hidden className="h-3.5 w-px self-center bg-border" />
      <span className="text-foreground/80">{trail}</span>
    </p>
  );
}
