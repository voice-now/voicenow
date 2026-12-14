import { redirect } from 'next/navigation';

/**
 * Legacy return path targeted by Meta Hub redirects (`?connected=1&channel=whatsapp`).
 * Redirects cleanly to `/integrations` while preserving safe query parameters.
 */
export default async function SettingsChannelsRedirectPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const next = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (typeof value === 'string') {
      next.set(key, value);
    } else if (Array.isArray(value) && typeof value[0] === 'string') {
      next.set(key, value[0]);
    }
  }
  const query = next.toString();
  redirect(query ? `/integrations?${query}` : '/integrations');
}
