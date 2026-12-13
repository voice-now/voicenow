// Extended UI gate: verifies the static audit (DESIGN.md rules + Blush assets +
// local font) and the CLI flag contract of `web/scripts/ui-gate.mjs`.
// Run: node --test web/tests/ui-gate-audit.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const REPO_ROOT = path.resolve(WEB_DIR, '..');
const GATE_SCRIPT = path.join(WEB_DIR, 'scripts', 'ui-gate.mjs');

const gate = await import(pathToFileURL(GATE_SCRIPT).href);

function makeTempDir() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'ui-gate-audit-'));
}

function runStaticGate(extraArgs = []) {
  const outDir = makeTempDir();
  const result = spawnSync(process.execPath, [GATE_SCRIPT, '--static-only', ...extraArgs, '--out-dir', outDir], {
    cwd: REPO_ROOT,
    encoding: 'utf8',
    timeout: 120_000,
  });
  return { ...result, outDir, reportPath: path.join(outDir, 'report.json') };
}

test('ui-gate --static-only lulus dengan Blush assets, font, dan audit terstruktur', () => {
  const run = runStaticGate();
  try {
    assert.equal(run.status, 0, run.stderr);
    const summary = JSON.parse(run.stdout);
    assert.equal(summary.passed, true);
    assert.equal(summary.blushAssetsChecked, 9);
    assert.deepEqual(summary.blushAssetsMissing, []);
    assert.equal(summary.fontChecked, true);
    assert.equal(typeof summary.staticFindingsCount, 'number');
    assert.equal(typeof summary.warningsCount, 'number');
    assert.equal(summary.checksCount, 0);

    const report = JSON.parse(fs.readFileSync(run.reportPath, 'utf8'));
    assert.equal(report.passed, true);
    assert.equal(report.blushAssetsChecked, 9);
    assert.deepEqual(report.blushAssetsMissing, []);
    assert.equal(report.fontChecked, true);
    assert.deepEqual(report.assetFailures, []);
    assert.ok(Array.isArray(report.staticFindings));
    assert.ok(report.warnings.every((warning) => warning.rule === 'no-heavy-shadow'));
    assert.ok(Array.isArray(report.appFindings));
  } finally {
    fs.rmSync(run.outDir, { recursive: true, force: true });
  }
});

test('parseArgs menjaga seluruh flag lama tetap kompatibel', () => {
  const opts = gate.parseArgs(
    [
      '--url',
      'http://127.0.0.1:4000',
      '--routes',
      '/login,/demo',
      '--out-dir',
      'tmp/ui-gate-out',
      '--static-only',
      '--strict-static',
      '--fail-console',
    ],
    REPO_ROOT,
  );
  assert.equal(opts.url, 'http://127.0.0.1:4000');
  assert.deepEqual(opts.routes, ['/login', '/demo']);
  assert.equal(opts.outDir, path.resolve(REPO_ROOT, 'tmp/ui-gate-out'));
  assert.equal(opts.staticOnly, true);
  assert.equal(opts.strictStatic, true);
  assert.equal(opts.failOnConsoleError, true);
  assert.equal(opts.includeAppRoutes, false);
});

test('--include-app-routes menambahkan route inti tanpa duplikasi', () => {
  const base = gate.parseArgs(['--routes', '/login'], REPO_ROOT);
  assert.deepEqual(base.routes, ['/login']);

  const withApp = gate.parseArgs(['--routes', '/login', '--include-app-routes'], REPO_ROOT);
  assert.deepEqual(withApp.routes, ['/login', ...gate.APP_ROUTES]);
  assert.equal(withApp.includeAppRoutes, true);

  const overlapping = gate.parseArgs(['--routes', '/inbox,/login', '--include-app-routes'], REPO_ROOT);
  assert.deepEqual(overlapping.routes, ['/inbox', '/login', '/agents/config', '/settings', '/setup']);
  assert.equal(new Set(overlapping.routes).size, overlapping.routes.length);
});

test('CLI meneruskan --include-app-routes ke laporan runtime', () => {
  const run = runStaticGate(['--include-app-routes']);
  try {
    assert.equal(run.status, 0, run.stderr);
    const summary = JSON.parse(run.stdout);
    for (const route of gate.APP_ROUTES) {
      assert.ok(summary.routes.includes(route), `route ${route} tidak masuk daftar`);
    }
    assert.equal(new Set(summary.routes).size, summary.routes.length);
  } finally {
    fs.rmSync(run.outDir, { recursive: true, force: true });
  }
});

test('runStaticAudit memeriksa 9 PNG Blush kanonik dan font lokal di web/', () => {
  const audit = gate.runStaticAudit(WEB_DIR);
  assert.equal(audit.blushAssetsChecked, 9);
  assert.equal(gate.CANONICAL_BLUSH_ASSETS.length, 9);
  assert.deepEqual(audit.blushAssetsMissing, []);
  assert.equal(audit.fontChecked, true);
  assert.deepEqual(audit.assetFailures, []);
  assert.ok(Array.isArray(audit.findings));
  assert.ok(Array.isArray(audit.warnings));
  assert.ok(audit.findings.every((finding) => finding.rule !== 'no-heavy-shadow'));
  assert.ok(audit.warnings.every((warning) => warning.rule === 'no-heavy-shadow'));
  assert.ok(Array.isArray(audit.appFindings));
});

test('runStaticAudit memisahkan temuan ketat, warning shadow, app findings, dan aset hilang', () => {
  const root = makeTempDir();
  try {
    fs.mkdirSync(path.join(root, 'components'), { recursive: true });
    fs.writeFileSync(
      path.join(root, 'components', 'legacy.tsx'),
      [
        "const color = '#fff';",
        'const card = "shadow-lg shadow-[0_1px_2px_rgba(0,0,0,0.1)]";',
        'const cls = "transition-all w-[100vw]";',
      ].join('\n'),
    );
    fs.mkdirSync(path.join(root, 'app', '(app)'), { recursive: true });
    fs.writeFileSync(path.join(root, 'app', '(app)', 'page.tsx'), "const tint = 'rgb(0 0 0)';\n");
    fs.mkdirSync(path.join(root, 'public', 'images'), { recursive: true });
    fs.writeFileSync(path.join(root, 'public', 'images', 'blush-empty.png'), '');

    const audit = gate.runStaticAudit(root);
    const rules = audit.findings.map((finding) => finding.rule);
    assert.ok(rules.includes('no-literal-color'));
    assert.ok(rules.includes('no-arbitrary-shadow'));
    assert.ok(rules.includes('no-transition-all'));
    assert.ok(rules.includes('no-100vw'));
    assert.ok(rules.every((rule) => rule !== 'no-heavy-shadow'));
    assert.deepEqual(audit.warnings.map((warning) => warning.rule), ['no-heavy-shadow']);

    assert.equal(audit.appFindings.length, 1);
    assert.equal(audit.appFindings[0].rule, 'no-literal-color');
    assert.equal(audit.appFindings[0].file, 'app/(app)/page.tsx');

    assert.equal(audit.blushAssetsChecked, 9);
    assert.equal(audit.blushAssetsMissing.length, 8);
    assert.equal(audit.fontChecked, false);
    assert.equal(audit.assetFailures.length, 9);
    assert.ok(audit.assetFailures.includes('font_missing:public/fonts/instrument-sans-latin.woff2'));
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
});

test('CLI gagal ketika PNG Blush kanonik atau font lokal hilang', () => {
  const root = makeTempDir();
  const outDir = makeTempDir();
  try {
    fs.mkdirSync(path.join(root, 'components'), { recursive: true });
    fs.mkdirSync(path.join(root, 'public', 'images'), { recursive: true });
    for (const asset of gate.CANONICAL_BLUSH_ASSETS.slice(1)) {
      fs.writeFileSync(path.join(root, 'public', 'images', asset), '');
    }
    const result = spawnSync(process.execPath, [GATE_SCRIPT, '--static-only', '--out-dir', outDir], {
      cwd: root,
      encoding: 'utf8',
      timeout: 120_000,
    });
    assert.equal(result.status, 1, result.stderr);
    const summary = JSON.parse(result.stdout);
    assert.equal(summary.passed, false);
    assert.equal(summary.blushAssetsChecked, 9);
    assert.deepEqual(summary.blushAssetsMissing, ['blush-onboarding.png']);
    assert.equal(summary.fontChecked, false);
    assert.deepEqual(summary.assetFailures, [
      'blush_asset_missing:public/images/blush-onboarding.png',
      'font_missing:public/fonts/instrument-sans-latin.woff2',
    ]);
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
    fs.rmSync(outDir, { recursive: true, force: true });
  }
});

test('viewport terkunci tetap 390x844, 604x900, 1024x768, 1440x900', () => {
  assert.deepEqual(
    gate.VIEWPORTS.map((vp) => `${vp.width}x${vp.height}`),
    ['390x844', '604x900', '1024x768', '1440x900'],
  );
});
