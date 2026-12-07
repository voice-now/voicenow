// Default local/self-host Booking PWA. Deployments override it with
// NEXT_PUBLIC_BOOKING_URL (base URL) or NEXT_PUBLIC_BOOKING_PWA_URL (full board URL).
const DEFAULT_BOOKING_PWA_URL = 'http://localhost:8787';

// Normalise a base URL so `/` and `//` suffixes never leak into the final link.
function bookingBase(value: string | undefined): string {
  return (value ?? '').trim().replace(/\/+$/, '');
}

// Resolve the Booking PWA URL for this deployment. An explicit, safe override
// wins; otherwise fall back to the configured base or the local self-host default.
export function getBookingPwaUrl(
  configured = process.env.NEXT_PUBLIC_BOOKING_PWA_URL ?? '',
): string {
  const override = configured.trim();
  if (override) {
    try {
      const url = new URL(override);
      const local = url.hostname === '127.0.0.1' || url.hostname === 'localhost';
      if (!url.username && !url.password && (url.protocol === 'https:' || (local && url.protocol === 'http:'))) {
        return url.href;
      }
    } catch {
      // Use the deployment default below.
    }
  }
  return bookingBase(process.env.NEXT_PUBLIC_BOOKING_URL) || DEFAULT_BOOKING_PWA_URL;
}
