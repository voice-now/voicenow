#!/usr/bin/env node
/**
 * Browser regression for the first-owner signup claim race (v1.0.2).
 *
 * Run against an isolated, freshly-created Compose stack:
 *
 *   node web/tests/browser/signup-claim-race.mjs \
 *     --base-url http://127.0.0.1:4421 --out /tmp/signup-race-evidence
 *
 * Assertions:
 *  1. Fresh owner signup on /signup fires exactly one POST /api/install/claim,
 *     lands on /start with no console error, no 403 response and a live session
 *     (the reverse auth gate did not sign the new owner out).
 *  2. Repeating POST /api/install/claim twice as the committed owner returns
 *     200 owner for both calls with the same tenant.
 *  3. A second account signup receives 403 install_claimed and is sent back to
 *     /signup?error=install_claimed signed out instead of entering /start.
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

function parseArgs(argv) {
  const out = {
    baseUrl: process.env.SIGNUP_RACE_BASE_URL || 'http://127.0.0.1:4421',
    outDir: process.env.SIGNUP_RACE_OUT || '',
  };
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === '--base-url' && argv[i + 1]) out.baseUrl = argv[++i];
    else if (argv[i] === '--out' && argv[i + 1]) out.outDir = argv[++i];
  }
  out.baseUrl = out.baseUrl.replace(/\/+$/, '');
  return out;
}

async function loadPlaywright() {
  try {
    return await import('playwright');
  } catch {
    const npxRoot = path.join(os.homedir(), '.npm', '_npx');
    if (fs.existsSync(npxRoot)) {
      for (const sub of fs.readdirSync(npxRoot)) {
        const candidate = path.join(npxRoot, sub, 'node_modules', 'playwright', 'index.mjs');
        if (fs.existsSync(candidate)) return await import(pathToFileURL(candidate).href);
      }
    }
    throw new Error('Playwright not found in local node_modules or ~/.npm/_npx cache.');
  }
}

function sessionFromLocalStorage(page) {
  return page.evaluate(() => {
    for (const [key, value] of Object.entries(localStorage)) {
      if (!key.includes('-auth-token')) continue;
      try {
        const parsed = JSON.parse(value);
        if (parsed?.access_token) return { key, token: parsed.access_token, userId: parsed?.user?.id ?? null };
      } catch {
        // ignore non-JSON storage values
      }
    }
    return null;
  });
}

async function fillAndSubmitSignup(page, { username, email, password }) {
  await page.waitForSelector('#username', { timeout: 30000 });
  await page.waitForSelector('#email', { timeout: 30000 });
  await page.waitForSelector('#password', { timeout: 30000 });
  await page.waitForSelector('button[type=submit]:not([disabled])', { timeout: 30000 });
  await page.fill('#username', username);
  await page.fill('#email', email);
  await page.fill('#password', password);
  await page.click('button[type=submit]');
}

function monitor(page, baseUrl) {
  const consoleErrors = [];
  const pageErrors = [];
  const claimResponses = [];
  const badResponses = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });
  page.on('pageerror', (err) => pageErrors.push(String(err)));
  page.on('response', (res) => {
    const req = res.request();
    if (res.url().includes('/api/install/claim')) {
      claimResponses.push({ method: req.method(), status: res.status(), url: res.url() });
    }
    if (res.status() >= 400 && res.url().startsWith(baseUrl)) {
      badResponses.push({ method: req.method(), status: res.status(), url: res.url() });
    }
  });
  return { consoleErrors, pageErrors, claimResponses, badResponses };
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const outDir = opts.outDir || fs.mkdtempSync(path.join(os.tmpdir(), 'voicenow-signup-race-'));
  fs.mkdirSync(outDir, { recursive: true });
  const evidence = { baseUrl: opts.baseUrl, outDir, checks: {} };

  const pw = await loadPlaywright();
  const browser = await pw.chromium.launch({ headless: true });
  try {
    const stamp = Date.now();
    const ownerEmail = `owner-race-${stamp}@example.test`;
    const secondEmail = `second-race-${stamp}@example.test`;
    const password = ['Race', 'pass', String(stamp)].join('-');

    // 1. Fresh owner signup on a fresh volume.
    const ownerCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const ownerPage = await ownerCtx.newPage();
    const ownerLog = monitor(ownerPage, opts.baseUrl);
    await ownerPage.goto(`${opts.baseUrl}/signup`, { waitUntil: 'domcontentloaded' });
    await fillAndSubmitSignup(ownerPage, { username: 'Race Owner', email: ownerEmail, password });
    await ownerPage.waitForURL((u) => new URL(u).pathname === '/start', { timeout: 40000 });
    await ownerPage.waitForTimeout(1500);
    await ownerPage.screenshot({ path: path.join(outDir, 'owner-start.png'), fullPage: false });

    const ownerPath = new URL(ownerPage.url()).pathname;
    const ownerSession = await sessionFromLocalStorage(ownerPage);
    const ownerClaims = ownerLog.claimResponses.filter((r) => r.method === 'POST');
    assert.equal(ownerPath, '/start', `fresh owner must land on /start, got ${ownerPage.url()}`);
    assert.ok(ownerSession?.token, 'fresh owner session must still be stored after landing on /start');
    assert.equal(ownerClaims.length, 1, `expected one POST /api/install/claim, saw ${JSON.stringify(ownerClaims)}`);
    assert.equal(ownerClaims[0].status, 200);
    assert.deepEqual(ownerLog.consoleErrors, [], `owner console errors: ${ownerLog.consoleErrors.join(' | ')}`);
    assert.deepEqual(ownerLog.pageErrors, [], `owner page errors: ${ownerLog.pageErrors.join(' | ')}`);
    const ownerForbidden = ownerLog.badResponses.filter((r) => r.status === 403 && r.url.includes('/install/claim'));
    assert.deepEqual(ownerForbidden, [], `owner signup received forbidden claim response: ${JSON.stringify(ownerForbidden)}`);

    evidence.checks.ownerSignup = {
      ok: true,
      path: ownerPath,
      sessionUserId: ownerSession.userId,
      claimPosts: ownerClaims,
      consoleErrors: ownerLog.consoleErrors,
      pageErrors: ownerLog.pageErrors,
      badResponses: ownerLog.badResponses,
    };

    // 2. Duplicate claim API calls as the committed owner stay idempotent.
    const claimUrl = `${opts.baseUrl}/api/install/claim`;
    const postClaim = () => fetch(claimUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${ownerSession.token}` },
      body: '{}',
    });
    const [dupA, dupB] = await Promise.all([postClaim(), postClaim()]);
    const dupABody = await dupA.json();
    const dupBBody = await dupB.json();
    assert.equal(dupA.status, 200, `duplicate owner claim A -> ${dupA.status} ${JSON.stringify(dupABody)}`);
    assert.equal(dupB.status, 200, `duplicate owner claim B -> ${dupB.status} ${JSON.stringify(dupBBody)}`);
    assert.equal(dupABody.status, 'owner');
    assert.equal(dupBBody.status, 'owner');
    assert.equal(dupABody.tenant_id, dupBBody.tenant_id);
    assert.ok(dupABody.tenant_id, 'duplicate owner claim must return the claimed tenant');
    evidence.checks.duplicateOwnerClaim = {
      ok: true,
      statuses: [dupA.status, dupB.status],
      tenantIds: [dupABody.tenant_id, dupBBody.tenant_id],
    };

    // 3. A different second account is still refused with 403 install_claimed.
    const secondCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const secondPage = await secondCtx.newPage();
    const secondLog = monitor(secondPage, opts.baseUrl);
    await secondPage.goto(`${opts.baseUrl}/signup`, { waitUntil: 'domcontentloaded' });
    // The /signup form is already blocked after the first claim, so create the
    // second account through the same GoTrue proxy the page uses, then prove
    // the API refuses its claim and the browser login path signs it out.
    const anonKey = await secondPage.evaluate(() => window.__ENV__?.supabaseAnonKey || '');
    assert.ok(anonKey, 'runtime Supabase anon key missing from the dashboard page');
    const signupResponse = await fetch(`${opts.baseUrl}/auth/v1/signup`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', apikey: anonKey },
      body: JSON.stringify({ email: secondEmail, password }),
    });
    assert.equal(signupResponse.status, 200, `second account signup -> ${signupResponse.status}`);
    const signupBody = await signupResponse.json();
    assert.ok(signupBody.access_token, 'second account signup must return a session token');
    const rejection = await fetch(claimUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${signupBody.access_token}` },
      body: '{}',
    });
    const rejectionBody = await rejection.json();
    assert.equal(rejection.status, 403, `second account claim -> ${rejection.status}`);
    assert.equal(rejectionBody.code, 'install_claimed', `unexpected 403 body ${JSON.stringify(rejectionBody)}`);
    assert.equal(rejectionBody.status, 'refused');

    await secondPage.goto(`${opts.baseUrl}/login`, { waitUntil: 'domcontentloaded' });
    await secondPage.waitForSelector('#email', { timeout: 30000 });
    await secondPage.waitForSelector('#password', { timeout: 30000 });
    await secondPage.waitForSelector('button[type=submit]:not([disabled])', { timeout: 30000 });
    await secondPage.fill('#email', secondEmail);
    await secondPage.fill('#password', password);
    await secondPage.click('button[type=submit]');
    await secondPage.waitForURL(
      (u) => {
        const parsed = new URL(u);
        return parsed.pathname === '/signup' && parsed.searchParams.get('error') === 'install_claimed';
      },
      { timeout: 15000 },
    ).catch(async () => {
      throw new Error(`second account ended at ${secondPage.url()} without install_claimed error state`);
    });
    await secondPage.waitForTimeout(500);
    await secondPage.screenshot({ path: path.join(outDir, 'second-user-refused.png'), fullPage: false });
    const secondSession = await sessionFromLocalStorage(secondPage);
    const secondPath = new URL(secondPage.url()).pathname;
    const secondClaims = secondLog.claimResponses.filter((r) => r.method === 'POST');
    assert.equal(secondPath, '/signup', `refused second account must stay on /signup, got ${secondPage.url()}`);
    assert.equal(secondSession, null, 'refused second account must not keep a signed-in session');
    assert.equal(secondClaims.length, 1, `expected one browser claim POST for second account, saw ${JSON.stringify(secondClaims)}`);
    assert.equal(secondClaims[0].status, 403);
    evidence.checks.secondUserRejected = {
      ok: true,
      path: secondPath,
      rejectionStatus: rejection.status,
      rejectionBody,
      browserClaimPosts: secondClaims,
    };

    await ownerCtx.close();
    await secondCtx.close();
  } finally {
    await browser.close();
  }

  fs.writeFileSync(path.join(outDir, 'signup-claim-race.json'), JSON.stringify(evidence, null, 2));
  console.log(JSON.stringify(evidence, null, 2));
}

main().catch((err) => {
  console.error(err?.stack || String(err));
  process.exitCode = 1;
});
