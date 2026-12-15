// Regression for BUG-10: the OSS Help page must not link to the removed
// https://voicenow.id/docs page. The docs live in the OSS repository.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const source = readFileSync(path.join(WEB_DIR, 'components/settings/help-section.tsx'), 'utf8');

test('Help documentation points at the OSS repository docs', () => {
  assert.doesNotMatch(source, /projectUrl\('\/docs'\)/);
  assert.match(source, /https:\/\/github\.com\/voice-now\/voicenow\/tree\/main\/docs/);
});
