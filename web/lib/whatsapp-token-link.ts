/**
 * One-time WhatsApp token-link fragment capture.
 *
 * The link secret travels in the URL fragment so it never reaches access logs
 * or a Referer header. Next.js App Router can restore/replace the history
 * entry during hydration and drop the fragment before a client `useEffect`
 * runs, so the server-rendered page stores the fragment in an ephemeral window
 * global first. The client reads that value synchronously and removes both the
 * global and the fragment from the address bar. The secret is never logged.
 */

export type TokenLinkWindow = Window & {
  __vnWhatsappTokenLinkSecret?: unknown;
};

// Memory-only copy for this SPA tab. The auth shell can mount the page again
// after its session check; without this the second mount would see an already
// cleared fragment and claim the link was incomplete. It is cleared on submit
// and never written to storage or cookies.
let memorySecret: string | null = null;

export function tokenLinkFragment(hash: string): string {
  return String(hash || '').replace(/^#/, '').trim();
}

/** Read the pre-hydration capture first, then the live fragment as a fallback. */
export function capturedTokenLinkSecret(): string | null {
  if (typeof window === 'undefined') return memorySecret;
  const holder = window as TokenLinkWindow;
  const captured =
    typeof holder.__vnWhatsappTokenLinkSecret === 'string'
      ? holder.__vnWhatsappTokenLinkSecret.trim()
      : '';
  const secret =
    memorySecret || captured || tokenLinkFragment(window.location.hash);
  if (secret) memorySecret = secret;
  return secret || null;
}

/** Remove the transient window global once the secret is in memory/state. */
export function forgetTokenLinkSecret(): void {
  if (typeof window === 'undefined') return;
  delete (window as TokenLinkWindow).__vnWhatsappTokenLinkSecret;
}

/** Forget the link entirely after it was stored (or could not be captured). */
export function clearTokenLinkSecret(): void {
  memorySecret = null;
  forgetTokenLinkSecret();
  clearTokenLinkFragment();
}

/** Test seam: reset the module-scoped memory copy. */
export function resetTokenLinkSecretMemory(): void {
  memorySecret = null;
}

/** Drop the fragment from the address bar without adding a history entry. */
export function clearTokenLinkFragment(): void {
  if (typeof window === 'undefined' || !window.location.hash) return;
  try {
    window.history.replaceState(
      window.history.state,
      '',
      window.location.pathname + window.location.search,
    );
  } catch {
    // An unavailable history API must not stop the form from rendering.
  }
}

/**
 * Execute before React hydration so a router history replacement cannot strip
 * the fragment first. This only moves the existing fragment into an ephemeral
 * window property; it performs no network request and logs nothing.
 */
export const TOKEN_LINK_CAPTURE_SCRIPT =
  "(function(){try{var h=window.location.hash||'';if(h){var s=h.replace(/^#/,'').trim();if(s)window.__vnWhatsappTokenLinkSecret=s;}}catch(e){}})();";
