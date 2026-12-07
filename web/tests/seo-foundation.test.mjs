// SEO foundation guard (SEO-01, 12 Nov 2026).
// Run: node --test web/tests/seo-foundation.test.mjs
//
// These assert the *decisions* that regress easily: metadata must not be derived
// from the fail-closed admission gate, the homepage must own a canonical, the
// sitemap must never leak private/tracking URLs, and robots must not grow a
// bot-specific group that silently drops the private Disallows.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => fs.readFileSync(path.join(web, p), 'utf8');

const layout = read('app/layout.tsx');
const homePage = read('app/(marketing)/page.tsx');
const sitemap = read('app/sitemap.ts');
const robots = read('app/robots.ts');
const signupLayout = read('app/(auth)/signup/layout.tsx');
const loginLayout = read('app/(auth)/login/layout.tsx');

test('root metadata is product truth, not a runtime admission verdict', () => {
  assert.match(layout, /export const metadata: Metadata = \{/);
  assert.doesNotMatch(layout, /export async function generateMetadata/, 'metadata must not await the admission gate');
  for (const stale of ['sedang dalam persiapan', 'Coming Soon', 'sedang kami siapkan']) {
    assert.ok(!layout.includes(stale), `root metadata still ships a prelaunch phrase: ${stale}`);
  }
});

test('root layout does not set a global canonical that would point every page home', () => {
  const metadataBlock = layout.slice(layout.indexOf('export const metadata'), layout.indexOf('export default async function RootLayout'));
  assert.doesNotMatch(metadataBlock, /canonical/, 'canonical in root layout leaks to every route');
});

test('homepage declares its own canonical', () => {
  assert.match(homePage, /alternates: \{ canonical: '\/' \}/);
  assert.match(homePage, /from '@\/components\/marketing\/landing-view'/);
});

test('auth pages are noindex via readable meta robots, not via robots.txt Disallow', () => {
  for (const [name, source, canonical] of [
    ['signup', signupLayout, '/signup'],
    ['login', loginLayout, '/login'],
  ]) {
    assert.match(source, /robots: \{ index: false, follow: false \}/, `${name} must be noindex`);
    assert.ok(source.includes(`canonical: '${canonical}'`), `${name} canonical`);
    assert.doesNotMatch(robots, new RegExp(`'${canonical}'`), `${name} must stay crawlable so noindex is readable`);
  }
});

test('sitemap lists only public canonical paths and never a localhost origin', () => {
  const paths = [...sitemap.matchAll(/'(\/[^']*)'/g)].map((m) => m[1]);
  assert.ok(paths.includes('/'), 'homepage');
  assert.ok(paths.includes('/pricing'));
  for (const forbidden of ['/login', '/signup', '/dashboard', '/admin', '/api', '/onboarding']) {
    assert.ok(!paths.includes(forbidden), `private path leaked into sitemap: ${forbidden}`);
  }
  assert.doesNotMatch(sitemap, /localhost|http:\/\//, 'sitemap must use the production origin');
  assert.doesNotMatch(sitemap, /lastModified\s*:/, 'static list must not claim a fresh lastmod');
  assert.match(sitemap, /absoluteUrl/, 'URLs must come from the single origin owner');
});

test('robots keeps every private Disallow and declares the sitemap', () => {
  for (const p of [
    '/admin', '/dashboard', '/billing', '/settings', '/onboarding', '/operations',
    '/realtime', '/live', '/tickets',
    // Surface terautentikasi yang dulu lolos dari daftar:
    '/inbox', '/calls', '/call', '/reservations', '/knowledge',
    '/integrations', '/activity', '/analytics', '/agents', '/help', '/auth', '/internal',
  ]) {
    assert.ok(robots.includes(`'${p}'`), `robots lost private rule ${p}`);
  }
  assert.match(robots, /sitemap: absoluteUrl\('\/sitemap\.xml'\)/);
  // A bot-specific group REPLACES the `*` match for that bot. Adding one without
  // repeating every Disallow would open the private routes to that crawler.
  const userAgents = [...robots.matchAll(/userAgent:\s*([^,\n]+)/g)].map((m) => m[1].trim());
  assert.deepEqual(userAgents, ["'*'"], 'only the wildcard group may exist');
});

test('pricing schema reflects both real billing cycles and avoids merchant listing', () => {
  const pricing = read('app/(marketing)/pricing/page.tsx');
  assert.match(pricing, /annualPrice/, 'annual cycle must be represented');
  assert.match(pricing, /unitText/, 'each offer must state its billing unit');
  assert.doesNotMatch(pricing, /'@type': 'Product'/, 'physical Product triggers irrelevant merchant listing');
  assert.match(pricing, /dict\.pricing\.tiers/, 'prices must come from the single catalogue');
});

test('production origin fallback never becomes localhost', async () => {
  const { siteUrl, absoluteUrl } = await import('../lib/site-url.ts');
  const previous = process.env.NEXT_PUBLIC_SITE_URL;
  try {
    delete process.env.NEXT_PUBLIC_SITE_URL;
    assert.equal(siteUrl(), 'https://voicenow.id');
    assert.equal(absoluteUrl('/pricing'), 'https://voicenow.id/pricing');
    process.env.NEXT_PUBLIC_SITE_URL = 'not a url';
    assert.equal(siteUrl(), 'https://voicenow.id', 'invalid env must not win');
    process.env.NEXT_PUBLIC_SITE_URL = 'http://localhost:3000/';
    assert.equal(siteUrl(), 'http://localhost:3000', 'staging origin is honoured when explicit');
  } finally {
    if (previous === undefined) delete process.env.NEXT_PUBLIC_SITE_URL;
    else process.env.NEXT_PUBLIC_SITE_URL = previous;
  }
});
