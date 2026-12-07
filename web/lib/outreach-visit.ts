/** Attribution for the opaque link issued by the official WhatsApp sender. Tab scoped. */
export type SiteMode = 'ON' | 'OFF' | 'UNKNOWN';
export type OutreachVisit = { token: string; visit_id: string; session_id: string; occurred_at: string; coming_soon: SiteMode };
export type OutreachDemo = { visit: OutreachVisit; visit_id: string; session_id: string };
const key = 'vn_outreach_visit_v1';
const tokenPattern = /^[A-Za-z0-9_-]{32}$/;
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
let observed: SiteMode = 'UNKNOWN';
let entryDocument = false;

export function officialLink(search: string): string | null {
  const q = new URLSearchParams(search);
  const required = { utm_source: 'wa_sales', utm_medium: 'call', utm_campaign: 'outreach' };
  for (const [name, value] of Object.entries(required)) {
    if (q.getAll(name).length !== 1 || q.get(name) !== value) return null;
  }
  const tokens = q.getAll('utm_content');
  return tokens.length === 1 && tokenPattern.test(tokens[0]) ? tokens[0] : null;
}

export function clearVisit(): void {
  try { window.sessionStorage.removeItem(key); } catch {}
  entryDocument = false;
}

export function currentVisit(): OutreachVisit | null {
  try {
    const v = JSON.parse(window.sessionStorage.getItem(key) || 'null');
    if (!v || !tokenPattern.test(v.token) || !uuidPattern.test(v.visit_id) || !uuidPattern.test(v.session_id) ||
        !['ON','OFF','UNKNOWN'].includes(v.coming_soon) || !Number.isFinite(Date.parse(v.occurred_at))) return null;
    return v;
  } catch { return null; }
}

function visibleHumanPage(): boolean {
  return typeof document !== 'undefined' && document.visibilityState === 'visible' &&
    !(document as Document & {prerendering?: boolean}).prerendering &&
    !/bot\b|crawler|spider|preview|facebookexternalhit|whatsapp\/|slackbot/i.test(typeof navigator === 'undefined' ? '' : navigator.userAgent);
}

export function observeLanding(mode: SiteMode = observed): OutreachVisit | null {
  if (!visibleHumanPage() || window.location.pathname !== '/') return null;
  const token = officialLink(window.location.search);
  if (!token) { clearVisit(); return null; }
  const previous = currentVisit();
  const reloaded = typeof performance !== 'undefined' &&
    (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.type === 'reload';
  if (previous?.token === token && (entryDocument || reloaded) &&
      (mode === 'UNKNOWN' || previous.coming_soon === mode)) return previous;
  try {
    const reuse = previous?.token === token && entryDocument && previous.coming_soon === 'UNKNOWN';
    const visit: OutreachVisit = reuse ? { ...previous, coming_soon: mode } : {
      token, visit_id: crypto.randomUUID(), session_id: crypto.randomUUID(),
      occurred_at: new Date().toISOString(), coming_soon: mode,
    };
    window.sessionStorage.setItem(key, JSON.stringify(visit));
    entryDocument = true;
    return visit;
  } catch { return null; }
}

export function observeMode(closed: boolean): OutreachVisit | null {
  observed = closed ? 'ON' : 'OFF';
  const v = currentVisit();
  if (!v || v.coming_soon === observed) return null;
  if (window.location.pathname === '/') return observeLanding(observed);
  // A later opening on some other screen is not a new attributed landing.
  if (v.coming_soon !== 'UNKNOWN') clearVisit();
  return null;
}

export function demoAttempt(): OutreachDemo | null {
  if (!visibleHumanPage() || !/^\/(?:$|(?:pricing|booking|use-case|guide|language|compare|support|security)(?:\/|$))/.test(window.location.pathname)) return null;
  const v = window.location.pathname === '/' ? observeLanding() : currentVisit();
  return v ? { visit: v, visit_id: v.visit_id, session_id: crypto.randomUUID() } : null;
}

export function signupVisit(): string | null {
  const v = currentVisit();
  return v && v.coming_soon === 'OFF' && observed !== 'ON' ? v.visit_id : null;
}
