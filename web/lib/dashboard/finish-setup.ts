import type { WaStatus } from '@/lib/use-wa-status';

export type FinishSetupSignals = {
  isStaff: boolean;
  setup: boolean;
  status: string;
  waStatus: WaStatus;
  connected?: boolean;
  /** SetupGuide's current step; when it is the Connect WhatsApp step, the guide owns the CTA. */
  currentLabel?: string | null;
};

/**
 * Decide whether the dashboard should show the Finish setup reminder.
 *
 * Staff never see it. A connected number always hides it. While the tenant is
 * still in the draft setup branch, the SetupGuide is already on screen; the
 * reminder is skipped only when that guide's current step is the same Connect
 * WhatsApp action, so the two do not duplicate the CTA.
 */
export function shouldShowFinishSetup(signals: FinishSetupSignals): boolean {
  if (signals.isStaff) return false;
  if (signals.connected) return false;
  if (signals.status === 'active') return false;
  if (signals.status === 'expired' || signals.status === 'suspended') return false;
  if (signals.waStatus === 'logged_in') return false;

  if (signals.setup) {
    return signals.currentLabel !== 'connect';
  }

  // Outside the setup guide, only a known disconnected channel is enough to
  // show the reminder; loading/unknown must not flash a false warning.
  return signals.waStatus === 'offline' || signals.waStatus === 'qr_pending';
}
