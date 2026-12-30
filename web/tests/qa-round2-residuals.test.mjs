// Regression guard for Wave 2 re-verification residuals: no plan/trial funnel
// residue in shipped source, no dead legacy demo/onboarding sources, and
// disconnect/connect copy pointing at the real WhatsApp controls.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ROOT = path.resolve(WEB_DIR, '..');
const read = (rel) => readFileSync(path.join(WEB_DIR, rel), 'utf8');
const readRoot = (rel) => readFileSync(path.join(ROOT, rel), 'utf8');

test('bundle-visible analytics and SSE hooks carry no plan/trial funnel residue', () => {
  const analytics = read('lib/analytics.ts');
  assert.doesNotMatch(analytics, /trial_start_clicked|plan_intent|\bPLANS\b|'starter'|'pro'|'business'/);
  assert.match(analytics, /track\('signup_completed', \{\s*method:/);
  const sse = read('hooks/use-sse.ts');
  assert.doesNotMatch(sse, /tier-\(|starter|enterprise|pricing|compare|signup\\?\/|login\\?\//);
  assert.match(sse, /NAVIGATE_ALLOW = \/\^\\\/\(\?:\$\|booking\\\/\?\|language\\\/\?\|use-case/);
  assert.match(sse, /NAVIGATE_FRAG_ALLOW = \/\^\(\?:demo\|faq\|cara-kerja\|keamanan\|fitur\|kalkulator\|industri\)\$\/;/);
});

test('dead legacy onboarding steps and demo call provider are gone', () => {
  for (const rel of [
    'components/marketing/call-session-provider.tsx',
    'components/onboarding/step-business.tsx',
    'components/onboarding/step-agent-config.tsx',
    'components/onboarding/step-knowledge.tsx',
    'components/onboarding/step-publish.tsx',
    'components/onboarding/step-whatsapp.tsx',
  ]) {
    assert.equal(existsSync(path.join(WEB_DIR, rel)), false, `${rel} must stay deleted`);
  }
  assert.doesNotMatch(read('lib/start/tenant.ts'), /step-business/);
  assert.doesNotMatch(read('app/globals.css'), /call-session-provider/);
});

test('disconnect and channel-management copy matches the real status card and routes', () => {
  const statusCard = read('components/integrations/whatsapp-status-card.tsx');
  assert.match(statusCard, /await disconnectChannel\(\)/);
  assert.match(read('app/(app)/dashboard/page.tsx'), /<WhatsappStatusCard/);
  assert.doesNotMatch(read('app/(app)/integrations/page.tsx'), /<WhatsappStatusCard/);
  assert.match(read('app/(app)/integrations/page.tsx'), /<SettingsChannelsSection/);

  const helpEn = read('lib/i18n/dictionaries/help.en.ts');
  const helpId = read('lib/i18n/dictionaries/help.id.ts');
  assert.match(helpEn, /Disconnect in the WhatsApp status card/);
  assert.match(helpEn, /Integrations page at \/integrations/);
  assert.doesNotMatch(helpEn, /Open Settings → Channels and disconnect/);
  assert.match(helpId, /kartu status WhatsApp/);
  assert.match(helpId, /halaman Integrasi, \/integrations/);
  assert.doesNotMatch(helpId, /Pengaturan → Kanal lalu putuskan/);

  const onboardingEn = read('lib/i18n/dictionaries/onboarding.en.ts');
  const onboardingId = read('lib/i18n/dictionaries/onboarding.id.ts');
  assert.match(onboardingEn, /Dashboard, Integrations, or the WhatsApp app/);
  assert.doesNotMatch(onboardingEn, /disconnect at any time from Settings → Channels/);
  assert.match(onboardingId, /Dashboard, Integrasi, atau aplikasi WhatsApp/);
  assert.doesNotMatch(onboardingId, /dari Pengaturan → Kanal/);

  const meta = read('lib/i18n/dictionaries/meta-signup.ts');
  assert.match(meta, /Open Settings → Channels/);
  assert.match(meta, /Buka Pengaturan → Kanal/);
  assert.doesNotMatch(meta, /Open Integrations|Buka Integrasi/);
});

test('legacy /onboarding route redirects to /start', () => {
  const page = read('app/(auth)/onboarding/page.tsx');
  assert.match(page, /router\.replace\('\/start'\)/);
  assert.match(page, /return null;/);
});

test('dead credit and plan CSS selectors are gone', () => {
  const css = read('app/globals.css');
  assert.doesNotMatch(css, /vn-credit|vn-ws-plan|kredit terpadu/);
  assert.match(css, /\.vn-console \.vn-profile/);
});

test('SSE navigation allowlist mirrors backend src/tools/browser.py', () => {
  const sse = read('hooks/use-sse.ts');
  const backend = readRoot('src/tools/browser.py');
  const webAllow = sse.match(/const NAVIGATE_ALLOW = \/(.+)\/;/)?.[1];
  const webFrag = sse.match(/const NAVIGATE_FRAG_ALLOW = \/(.+)\/;/)?.[1];
  const pyAllow = backend.match(/_NAVIGATE_PATH_ALLOW = re\.compile\(r"(.+)"\)/)?.[1];
  const pyFrag = backend.match(/_NAVIGATE_FRAG_ALLOW = re\.compile\(r"(.+)"\)/)?.[1];
  assert.ok(webAllow && webFrag && pyAllow && pyFrag);
  assert.equal(webAllow, pyAllow);
  assert.equal(webFrag, pyFrag);
});

test('Draft A discloses the 2f119ca stale snapshot and avoids claiming merge to main', () => {
  const posts = readRoot('docs/launch/release-posts.md');
  const draftA = posts.split('## 1A.')[1].split('## 1B.')[0];
  assert.match(draftA, /old Help FAQ contradiction/);
  assert.match(draftA, /Delete-account\s+dialog promising a 30-day deletion deadline/);
  assert.match(draftA, /web\/public\/conversations\/README\.md/);
  assert.match(draftA, /\$id` URLs return 404/);
  assert.match(draftA, /shipped in `v1\.0\.1` at commit\s+`3e26527`/);
  assert.match(draftA, /fixed in tag\s+`v1\.0\.1` \(`3e26527`\), not in tag `v1\.0\.0`/);
  assert.doesNotMatch(draftA, /on `main`|merged after this tag/);
});

test('owner decision and Draft B v1.0.2 scope are documented', () => {
  const launch = readRoot('docs/launch/README.md');
  const posts = readRoot('docs/launch/release-posts.md');
  assert.match(launch, /keep `v1\.0\.0` at `2f119ca`; `v1\.0\.1` published at `3e26527`; review and publish `v1\.0\.2` candidate after approval/);
  assert.match(launch, /12 vulnerabilities/);
  assert.match(posts, /Voice Now v1\.0\.2 is a patch over v1\.0\.1/);
  assert.match(posts, /0016_drop_consents\.sql` permanently deletes/);
  assert.match(posts, /First-owner signup race fixed/);
});
