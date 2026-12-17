import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(web, 'package.json'))('typescript');
const read = (p) => fs.readFileSync(path.join(web, p), 'utf8');
function loadDictionary(locale) {
  const mod = { exports: {} };
  const js = ts.transpileModule(read(`lib/i18n/dictionaries/onboarding.${locale}.ts`), {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText;
  new Function('module', 'exports', js)(mod, mod.exports);
  return mod.exports[locale === 'en' ? 'onboardingEn' : 'onboardingId'];
}
const en = loadDictionary('en');
const id = loadDictionary('id');

// The consent step describes a self-hosted install: rows on the operator's own
// server, nothing leaving it by default, and no promise the software cannot keep.
test('EN consent names the storage, the default-on-nothing-egress and the deletion page', () => {
  const copy = JSON.stringify(en.consent);
  assert.match(copy, /public\.inbox_threads/);
  assert.match(copy, /public\.inbox_messages/);
  assert.match(copy, /public\.rag_documents/);
  assert.match(copy, /public\.meta_channels/);
  assert.match(copy, /META_TOKEN_ENCRYPTION_KEY/);
  assert.match(copy, /Nothing by default/);
  assert.match(copy, /No telemetry, no usage reporting, no phone-home/);
  assert.match(copy, /does not delete business data on a schedule/);
  assert.match(copy, /docs\/setup\/privacy-and-data\.md/);
  assert.match(copy, /your responsibility/i);
  assert.match(copy, /github\.com\/voice-now\/voicenow\/issues/);
});
test('consent copy carries no managed-service vocabulary in either locale', () => {
  for (const dictionary of [en, id]) {
    const copy = JSON.stringify(dictionary.consent);
    assert.doesNotMatch(copy, /\b(trial|pricing|credits?|subscription|plan)\b/i);
    assert.doesNotMatch(copy, /GDPR compliant|we never share/i);
  }
});
test('ID consent renders the same self-hosted copy and keeps its canonical notice', () => {
  assert.equal(id.consent.s1a, en.consent.s1a);
  assert.equal(id.consent.s3a, en.consent.s3a);
  assert.notEqual(id.consent.inboxDisclosure, en.consent.inboxDisclosure);
  assert.match(id.consent.inboxDisclosure, /AI Inbox adalah bagian Voice Now/);
});
