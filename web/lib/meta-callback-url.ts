/**
 * Callback URL the operator must paste into Meta.
 *
 * The API sits behind the dashboard's `/api` proxy, so `request.base_url` can
 * be an internal service address. When the backend already knows the public
 * origin (`PUBLIC_BASE_URL`) its value wins; otherwise the browser's own origin
 * is the truthful address Meta has to reach.
 */
export function runtimeCallbackUrl(
  data: { callback_url: string; origin_configured: boolean },
  origin: string,
  apiBase: string,
): string {
  if (data.origin_configured) return data.callback_url;
  if (!origin) return data.callback_url;
  try {
    return new URL(`${apiBase}/api/meta/webhook`, origin).toString();
  } catch {
    return data.callback_url;
  }
}

/** True when Meta would never reach this origin (it requires public HTTPS). */
export function isLocalCallback(callbackUrl: string): boolean {
  try {
    const host = new URL(callbackUrl).hostname;
    return (
      host === 'localhost' ||
      host === '127.0.0.1' ||
      host === '0.0.0.0' ||
      host === '[::1]' ||
      host === '::1' ||
      host.endsWith('.localhost') ||
      host.endsWith('.local')
    );
  } catch {
    return false;
  }
}
