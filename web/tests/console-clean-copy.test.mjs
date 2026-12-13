/**
 * Clean console microcopy in Settings and the legacy onboarding/studio steps.
 *
 * These assertions pin the review outcome: the small helper sentences that
 * repeated the field label or the heading are gone, while the copy that carries
 * real meaning (consent, validation, templates, save action, DESIGN.md tokens)
 * stays.
 *
 * Run: cd web && node --test tests/console-clean-copy.test.mjs
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function read(relative) {
  return readFileSync(path.join(ROOT, relative), 'utf8');
}

const SETTINGS = read('app/(app)/settings/page.tsx');
const CONSENT = read('app/(app)/settings/inbox-consent.tsx');
const TOKENS = read('components/settings/agent-tokens-panel.tsx');
const PROVIDERS = read('components/integrations/provider-status-panel.tsx');
const DASHBOARD = read('app/(app)/dashboard/page.tsx');
const SETUP_GUIDE = read('components/dashboard/setup-guide.tsx');
const STEP_BUSINESS = read('components/onboarding/step-business.tsx');
const STEP_AGENT = read('components/onboarding/step-agent-config.tsx');
const STEP_KNOWLEDGE = read('components/onboarding/step-knowledge.tsx');
const ALUR = read('app/(app)/agents/alur/page.tsx');
const TEMPLATE = read('components/agents/config/ConfigTemplateSection.tsx');

test('settings keeps one save action and drops the helper sentences around it', () => {
  assert.doesNotMatch(SETTINGS, /One save applies to every section\./);
  assert.doesNotMatch(SETTINGS, /Satu simpan berlaku untuk semua bagian\./);
  assert.doesNotMatch(SETTINGS, /Applies immediately across the console\./);
  assert.doesNotMatch(SETTINGS, /Berlaku seketika di seluruh console\./);
  assert.doesNotMatch(SETTINGS, /s\.profile\.emailHelper/);

  // Real states stay: the one save action, switch rows, hash links, Danger Zone.
  const saveButtons = SETTINGS.match(/data-testid="settings-save"/g) ?? [];
  assert.equal(saveButtons.length, 1, 'the page keeps exactly one save button');
  assert.match(SETTINGS, /#set-\$\{next\}/);
  assert.match(SETTINGS, /hashchange/);
  assert.match(SETTINGS, /<Switch/);
  assert.match(SETTINGS, /<AccountSecurity \/>/);
  assert.match(SETTINGS, /<DeleteRequest \/>/);
});

test('the inbox consent card drops the redundant tick-the-box hint', () => {
  assert.doesNotMatch(CONSENT, /Tick the box after reading/);
  assert.doesNotMatch(CONSENT, /Centang kotak setelah membaca/);
  // The consent itself stays explicit.
  assert.match(CONSENT, /I have read and agree/);
  assert.match(CONSENT, /Record consent/);
});

test('the legacy business step stops echoing its own labels', () => {
  assert.doesNotMatch(STEP_BUSINESS, /tb\.flowNote/);
  assert.doesNotMatch(STEP_BUSINESS, /tb\.zoneHint/);
  assert.doesNotMatch(STEP_BUSINESS, /tb\.verticals\[id\]\.desc/);
  assert.match(STEP_BUSINESS, /aria-describedby=\{verticalErr \? 'biz-vertical-err' : undefined\}/);
  assert.match(STEP_BUSINESS, /\{verticalErr \? <p id="biz-vertical-err"/);
});

test('the agent-config step drops the register, language and phone hints', () => {
  assert.doesNotMatch(STEP_AGENT, /tb\.registerHint/);
  assert.doesNotMatch(STEP_AGENT, /tb\.languageHint/);
  assert.doesNotMatch(STEP_AGENT, /tb\.phoneHint/);
  assert.doesNotMatch(STEP_AGENT, /biz-phone-hint/);
  assert.match(STEP_AGENT, /aria-describedby=\{phoneErr \? 'biz-phone-err' : undefined\}/);
});

test('the knowledge step keeps the functional hints and drops the filler', () => {
  assert.doesNotMatch(STEP_KNOWLEDGE, /tk\.guideServicesNote/);
  assert.doesNotMatch(STEP_KNOWLEDGE, /tk\.descHint/);
  assert.match(STEP_KNOWLEDGE, /tk\.docsHint/);
});

test('the studio surfaces drop the repeated explanatory sentences', () => {
  assert.doesNotMatch(ALUR, /Details already mentioned are reused/);
  assert.doesNotMatch(TEMPLATE, /c\.template\.applyBody/);
  assert.match(TEMPLATE, /c\.template\.applyTitle/);
});

test('the owned console surfaces stay on DESIGN.md tokens only', () => {
  const sources = [
    ['settings/page.tsx', SETTINGS],
    ['settings/inbox-consent.tsx', CONSENT],
    ['settings/agent-tokens-panel.tsx', TOKENS],
    ['integrations/provider-status-panel.tsx', PROVIDERS],
    ['dashboard/page.tsx', DASHBOARD],
    ['dashboard/setup-guide.tsx', SETUP_GUIDE],
    ['onboarding/step-business.tsx', STEP_BUSINESS],
    ['onboarding/step-agent-config.tsx', STEP_AGENT],
    ['agents/config/ConfigTemplateSection.tsx', TEMPLATE],
  ];
  for (const [name, source] of sources) {
    assert.doesNotMatch(source, /#[0-9a-fA-F]{3,8}\b/, `${name}: raw hex color`);
    assert.doesNotMatch(source, /\brgba?\s*\(/, `${name}: raw rgb color`);
    assert.doesNotMatch(source, /\btransition-all\b/, `${name}: transition-all`);
    assert.doesNotMatch(source, /\bshadow-(?:lg|xl|2xl)\b/, `${name}: heavy shadow`);
    assert.doesNotMatch(source, /\bshadow-\[/, `${name}: arbitrary shadow`);
  }
  // The warning surfaces use --warning / bg-warning-soft, never the amber palette.
  assert.doesNotMatch(TOKENS, /\bamber-/);
  assert.doesNotMatch(PROVIDERS, /\bamber-/);
  assert.match(TOKENS, /bg-warning-soft/);
  assert.match(TOKENS, /border-border/);
});
