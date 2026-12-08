import type { MetadataRoute } from 'next';

/**
 * Sole owner of `/robots.txt` for the app-only build.
 *
 * Everything this repository serves is either an auth screen (`/login`,
 * `/signup`, password reset) or a signed-in workspace (`app/(app)`); the public
 * site with its features and legal pages is served from the project site and is
 * not part of this deployment. Listing individual routes here only ever rots:
 * the previous version disallowed a fixed list of dashboard paths and pointed
 * crawlers at a sitemap of marketing pages that no longer exist.
 *
 * So the whole origin is closed instead. This is a hint, not access control —
 * AuthGate remains the real gate. The auth screens also carry their own
 * `noindex` metadata.
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: '*',
      disallow: '/',
    },
  };
}
