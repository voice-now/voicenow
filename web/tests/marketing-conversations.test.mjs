import assert from 'node:assert/strict';
import { test } from 'node:test';
import { selectConversation } from '../lib/marketing/conversations.ts';

const recording = (slug, overrides = {}) => ({
  slug,
  useCase: 'hospitality',
  audioSrc: '/conversations/fixture.wav',
  durationSec: 30,
  locale: 'id',
  isSample: false,
  title: 'Fixture',
  turns: [],
  ...overrides,
});

test('the curated recording takes priority over another playable recording in the same language', () => {
  const curated = recording('hospitality-cek-ketersediaan');
  const other = recording('hospitality-other');
  assert.equal(selectConversation([other, curated], 'hospitality', 'id'), curated);
});

test('each locale independently selects its curated recording', () => {
  const indonesian = recording('hospitality-cek-ketersediaan');
  const english = recording('hospitality-availability-check', { locale: 'en' });
  const rows = [indonesian, english];
  assert.equal(selectConversation(rows, 'hospitality', 'en'), english);
  assert.equal(selectConversation(rows, 'hospitality', 'id'), indonesian);
  assert.equal(selectConversation([indonesian], 'hospitality', 'en'), undefined);
});

test('only real recordings with audio for the matching industry are playable', () => {
  const valid = recording('hospitality-welcome');
  const ineligible = [
    recording('hospitality-cek-ketersediaan', { audioSrc: '  ' }),
    recording('transcript-only', { isSample: true }),
    recording('other-industry', { useCase: 'retail' }),
    recording('qa-hospitality'),
    recording('fup2-uji-hospitality'),
  ];
  assert.equal(selectConversation(ineligible, 'hospitality', 'id'), undefined);
  assert.equal(selectConversation([...ineligible, valid], 'hospitality', 'id'), valid);
});
