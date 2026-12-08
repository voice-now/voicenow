/**
 * Origin of the project site — the public site and the managed cloud that live
 * OUTSIDE this deployment.
 *
 * This repository ships the app only. Feature pages, the managed cloud and the
 * legal documents (privacy policy, terms of service) are published on
 * `voicenow.id`; a relative `/privacy` or `/terms` link in this app would be a
 * 404 on a fresh self-hosted install, which is worse than no link at all.
 *
 * Forks that publish their own site set `NEXT_PUBLIC_PROJECT_URL`; an unset or
 * invalid value falls back to the project origin so links never break silently.
 */
const DEFAULT_PROJECT_ORIGIN = 'https://voicenow.id';

export function projectOrigin(): string {
  const raw = process.env.NEXT_PUBLIC_PROJECT_URL?.trim();
  if (!raw) return DEFAULT_PROJECT_ORIGIN;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return DEFAULT_PROJECT_ORIGIN;
    return parsed.origin;
  } catch {
    return DEFAULT_PROJECT_ORIGIN;
  }
}

/** Absolute URL on the project site. No query, no tracking parameters. */
export function projectUrl(path = ''): string {
  if (!path) return projectOrigin();
  return `${projectOrigin()}${path.startsWith('/') ? path : `/${path}`}`;
}
