// node --test lib/marketing/plan-fit.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// Node 20 cannot load .ts. Compile the module by stripping the type syntax,
// so these assertions run against the real shipped source rather than a copy.
const src = readFileSync(new URL('./plan-fit.ts', import.meta.url), 'utf8');
const js = src
  .replace(/^export type[\s\S]*?};$/gm, '')
  .replace(/: TopupPick\[\]|: Topup\[\]|: Plan\[\]|: Fit|: Topup|: Plan|: number|: string/g, '')
  .replace(/new Array<number>/g, 'new Array')
  .replace(/new Map<number, number>/g, 'new Map')
  .replace(/const counts\s*=/, 'const counts =')
  .replace(/export /g, '');
const { cheapestTopup, planFit } = new Function(`${js}; return { cheapestTopup, planFit };`)();

const PLANS = [
  { tier: 'Pro', price: 299000, quotaMinutes: 300 },
  { tier: 'Business', price: 1499000, quotaMinutes: 2000 },
];
const TOPUPS = [
  { minutes: 100, price: 150000 },
  { minutes: 400, price: 500000 },
  { minutes: 1000, price: 1000000 },
];

const total = (picks) => picks.reduce((s, p) => s + p.price * p.count, 0);
const mins = (picks) => picks.reduce((s, p) => s + p.minutes * p.count, 0);

test('picks the smallest plan that covers the demand', () => {
  assert.equal(planFit(40, PLANS, TOPUPS).plan.tier, 'Pro');
  assert.equal(planFit(50, PLANS, TOPUPS).plan.tier, 'Pro');
  assert.equal(planFit(301, PLANS, TOPUPS).plan.tier, 'Business');
  assert.equal(planFit(2000, PLANS, TOPUPS).plan.tier, 'Business');
});

test('no top-up when the plan quota already covers it', () => {
  const fit = planFit(280, PLANS, TOPUPS);
  assert.deepEqual(fit.topups, []);
  assert.equal(fit.total, 299000);
});

test('beats greedy largest-first on the 950-minute case', () => {
  // greedy would buy 2x400 + 2x100 = Rp1,300,000 for 1000 minutes
  const picks = cheapestTopup(950, TOPUPS);
  assert.equal(total(picks), 1000000);
  assert.ok(mins(picks) >= 950);
});

test('always covers the shortfall', () => {
  for (const short of [1, 99, 100, 101, 450, 949, 950, 1050, 3333]) {
    assert.ok(mins(cheapestTopup(short, TOPUPS)) >= short, `short=${short}`);
  }
});

test('never pays more than buying the shortfall in the largest pack alone', () => {
  for (const short of [150, 450, 950, 1050, 2500]) {
    const naive = Math.ceil(short / 1000) * 1000000;
    assert.ok(total(cheapestTopup(short, TOPUPS)) <= naive, `short=${short}`);
  }
});

test('degenerate inputs do not throw', () => {
  assert.deepEqual(cheapestTopup(0, TOPUPS), []);
  assert.deepEqual(cheapestTopup(-5, TOPUPS), []);
  assert.deepEqual(cheapestTopup(100, []), []);
  assert.equal(planFit(0, PLANS, TOPUPS).plan.tier, 'Pro');
  assert.equal(planFit(NaN, PLANS, TOPUPS).total >= 0, true);
});
