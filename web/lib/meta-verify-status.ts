export type VerifyReportBadgeVariant = 'default' | 'secondary' | 'destructive';

export type VerifyReportBadge = {
  label: string;
  variant: VerifyReportBadgeVariant;
};

/**
 * Verify-tab report badge. The read-only graph-status poll can pass every Meta
 * Graph check while the saved binding is still `verified=false`; the channel is
 * not active then, so the report must not claim "Connected".
 */
export function verifyReportBadge(args: { ready: boolean; verified: boolean }): VerifyReportBadge {
  if (!args.ready) return { label: 'Action needed', variant: 'destructive' };
  if (args.verified) return { label: 'Connected', variant: 'default' };
  return {
    label: 'Meta checks passed — press Verify connection to activate',
    variant: 'secondary',
  };
}
