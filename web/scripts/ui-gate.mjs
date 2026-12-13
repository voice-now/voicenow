#!/usr/bin/env node
/**
 * VoiceNow UI Gate (`web/scripts/ui-gate.mjs`)
 *
 * Deterministic visual & DOM verification gate across 4 viewports:
 * 390x844, 604x900, 1024x768, 1440x900.
 *
 * Runtime checks (default mode):
 *  1. Zero horizontal overflow (`scrollWidth <= innerWidth`)
 *  2. Primary CTA (`[data-hero-cta], a[href="/quickstart"], a[href="/demo"], button[type="submit"]`) visible above fold on 390x844 & 604x900
 *  3. Card grid row height spread <= 2px (for visible multi-card grids)
 *  4. All visible `<img>` elements have `complete && naturalWidth > 0` after full scroll
 *  5. Background `<canvas>` / wave layers stay behind foreground headings & CTAs (z-order probe)
 *  6. Saves JSON report + baseline PNG screenshots per route & viewport
 *
 * Static audit of `components/` (always runs, `--static-only` skips the browser):
 *  - `no-literal-color`: raw `#hex` / `rgb(...)` / `rgba(...)` literals
 *  - `no-arbitrary-shadow`: `shadow-[...]`
 *  - `no-transition-all`: `transition-all` / `transition: all`
 *  - `no-100vw`: `100vw` (use `overflow-x: clip` / `100%`)
 *  - `no-heavy-shadow`: `shadow-lg` / `shadow-xl` / `shadow-2xl` — reported as
 *    `warnings` (legacy shadcn primitives shipped these before DESIGN.md locked)
 *  - `blushAssets`: all 9 canonical Blush Doodle PNGs in `public/images/`
 *  - `font`: local `public/fonts/instrument-sans-latin.woff2`
 * Informational (never fails the gate) `appFindings` are reported for
 * `app/(app)/`, ignoring `globals.css`, `tokens.css`, `aether-ribbon-mesh`, `voice-orb`.
 *
 * Usage:
 *   node web/scripts/ui-gate.mjs --url http://127.0.0.1:3001 --routes /login,/signup
 *   node web/scripts/ui-gate.mjs --static-only
 *   node web/scripts/ui-gate.mjs --static-only --strict-static
 *   node web/scripts/ui-gate.mjs --url http://127.0.0.1:3001 --include-app-routes
 */

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const VIEWPORTS = [
  { name: '390', width: 390, height: 844, checkFoldCta: true },
  { name: '604', width: 604, height: 900, checkFoldCta: true },
  { name: '1024', width: 1024, height: 768, checkFoldCta: false },
  { name: '1440', width: 1440, height: 900, checkFoldCta: false },
];

/** Core authenticated routes appended by `--include-app-routes`. */
const APP_ROUTES = ['/inbox', '/agents/config', '/settings', '/setup'];

/** Canonical Blush Doodle inventory (DESIGN.md §6) that must ship locally. */
const CANONICAL_BLUSH_ASSETS = [
  'blush-onboarding.png',
  'blush-empty.png',
  'blush-voice.png',
  'blush-start-unboxing.png',
  'blush-connect-phone.png',
  'blush-requests-waiting.png',
  'blush-requests-coffee.png',
  'blush-analytics-reading.png',
  'blush-broadcast-empty.png',
];

/** Instrument Sans must be self-hosted (offline Docker installs). */
const REQUIRED_FONT = path.join('public', 'fonts', 'instrument-sans-latin.woff2');

/** Intentional exceptions for decorative WebGL / audio-visual layers. */
const STATIC_EXCLUDES = ['globals.css', 'tokens.css', 'aether-ribbon-mesh', 'voice-orb'];

const STATIC_RULES = [
  { rule: 'no-literal-color', pattern: /#(?:[0-9a-fA-F]{3,8})\b|\brgba?\s*\(/ },
  { rule: 'no-arbitrary-shadow', pattern: /\bshadow-\[/ },
  { rule: 'no-transition-all', pattern: /\btransition-all\b|transition\s*:\s*all\b/ },
  { rule: 'no-100vw', pattern: /\b100vw\b/ },
];

const HEAVY_SHADOW_RULE = { rule: 'no-heavy-shadow', pattern: /\bshadow-(?:lg|xl|2xl)\b/ };

function looksLikeWebRoot(dir) {
  return (
    fs.existsSync(path.join(dir, 'components')) ||
    fs.existsSync(path.join(dir, 'src', 'components')) ||
    fs.existsSync(path.join(dir, 'app'))
  );
}

/**
 * Resolve the Next.js `web/` root. Keeps working when the CLI is invoked from
 * the repository root (`node web/scripts/ui-gate.mjs`) as well as from `web/`
 * (`npm run ui-gate`), without changing where the report is written.
 */
function resolveWebRoot(cwd = process.cwd()) {
  const scriptWebRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
  const candidates = [cwd, scriptWebRoot, path.join(cwd, 'web')];
  for (const candidate of candidates) {
    if (looksLikeWebRoot(candidate)) return path.resolve(candidate);
  }
  return path.resolve(cwd);
}

function parseArgs(argv, cwd = process.cwd()) {
  const hasMarketing = fs.existsSync(path.resolve(cwd, 'app/(marketing)/page.tsx'));
  const hasBookingOnboarding = fs.existsSync(path.resolve(cwd, 'src/app/onboarding/page.tsx'));
  const defaultRoutes = hasMarketing ? '/,/demo,/quickstart,/login' : hasBookingOnboarding ? '/login,/onboarding' : '/login,/signup';
  const defaultPort = hasMarketing ? '3000' : hasBookingOnboarding ? '3100' : '3001';
  const opts = {
    url: process.env.UI_GATE_URL || `http://127.0.0.1:${defaultPort}`,
    routes: (process.env.UI_GATE_ROUTES || defaultRoutes).split(',').filter(Boolean),
    outDir: path.resolve(cwd, 'tests/baselines/ui-gate'),
    staticOnly: false,
    strictStatic: false,
    failOnConsoleError: false,
    includeAppRoutes: false,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    if (a === '--url' && argv[i + 1]) opts.url = argv[++i];
    else if (a === '--routes' && argv[i + 1]) opts.routes = argv[++i].split(',').filter(Boolean);
    else if (a === '--out-dir' && argv[i + 1]) opts.outDir = path.resolve(cwd, argv[++i]);
    else if (a === '--static-only') opts.staticOnly = true;
    else if (a === '--strict-static') opts.strictStatic = true;
    else if (a === '--fail-console') opts.failOnConsoleError = true;
    else if (a === '--include-app-routes') opts.includeAppRoutes = true;
  }
  if (opts.includeAppRoutes) {
    for (const route of APP_ROUTES) {
      if (!opts.routes.includes(route)) opts.routes.push(route);
    }
  }
  return opts;
}

function walkFiles(dir, exts) {
  const results = [];
  if (!fs.existsSync(dir)) return results;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === '.next') continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) results.push(...walkFiles(full, exts));
    else if (exts.some((ext) => entry.name.endsWith(ext))) results.push(full);
  }
  return results;
}

function isExcludedStaticPath(relPath) {
  return STATIC_EXCLUDES.some((needle) => relPath.includes(needle));
}

/** Scan a directory for DESIGN.md anti-patterns. Heavy shadows become `warnings`. */
function auditDirectory(webRoot, dir) {
  const findings = [];
  const warnings = [];
  for (const file of walkFiles(dir, ['.tsx', '.ts', '.css'])) {
    const rel = path.relative(webRoot, file).split(path.sep).join('/');
    if (isExcludedStaticPath(rel)) continue;
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    lines.forEach((line, idx) => {
      const trimmed = line.trim();
      if (trimmed.startsWith('//') || trimmed.startsWith('*')) return;
      for (const { rule, pattern } of STATIC_RULES) {
        if (pattern.test(line)) findings.push({ rule, file: rel, line: idx + 1 });
      }
      if (HEAVY_SHADOW_RULE.pattern.test(line)) {
        warnings.push({ rule: HEAVY_SHADOW_RULE.rule, file: rel, line: idx + 1 });
      }
    });
  }
  return { findings, warnings };
}

/**
 * Static audit: strict rules under `components/`, informational findings under
 * `app/(app)/`, plus canonical Blush PNG + local font presence.
 *
 * @param {string} webRoot Next.js web root (resolved defensively).
 */
function runStaticAudit(webRoot) {
  const webDir = resolveWebRoot(webRoot);
  const srcComponents = path.join(webDir, 'src', 'components');
  const componentsDir = fs.existsSync(srcComponents) ? srcComponents : path.join(webDir, 'components');
  const componentsAudit = auditDirectory(webDir, componentsDir);
  const appAudit = auditDirectory(webDir, path.join(webDir, 'app', '(app)'));

  const blushAssetsMissing = CANONICAL_BLUSH_ASSETS.filter(
    (asset) => !fs.existsSync(path.join(webDir, 'public', 'images', asset)),
  );
  const fontChecked = fs.existsSync(path.join(webDir, REQUIRED_FONT));
  const assetFailures = [
    ...blushAssetsMissing.map((asset) => `blush_asset_missing:public/images/${asset}`),
    ...(fontChecked ? [] : [`font_missing:${REQUIRED_FONT.split(path.sep).join('/')}`]),
  ];

  return {
    findings: componentsAudit.findings,
    warnings: componentsAudit.warnings,
    appFindings: [...appAudit.findings, ...appAudit.warnings],
    blushAssetsChecked: CANONICAL_BLUSH_ASSETS.length,
    blushAssetsMissing,
    fontChecked,
    assetFailures,
  };
}

async function loadPlaywright() {
  try {
    return await import('playwright');
  } catch {
    const npxRoot = path.join(os.homedir(), '.npm', '_npx');
    if (fs.existsSync(npxRoot)) {
      for (const sub of fs.readdirSync(npxRoot)) {
        const candidate = path.join(npxRoot, sub, 'node_modules', 'playwright', 'index.mjs');
        if (fs.existsSync(candidate)) {
          return await import(pathToFileURL(candidate).href);
        }
      }
    }
    throw new Error('Playwright not found in local node_modules or ~/.npm/_npx cache.');
  }
}

async function launchBrowser(pw) {
  const chromePath = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
  try {
    return await pw.chromium.launch({ headless: true });
  } catch (err) {
    if (fs.existsSync(chromePath)) {
      return await pw.chromium.launch({ headless: true, executablePath: chromePath });
    }
    throw err;
  }
}

function routeSlug(route) {
  const clean = route.replace(/^\/+|\/+$/g, '');
  return clean ? clean.replace(/[^a-zA-Z0-9_-]+/g, '_') : 'home';
}

async function inspectPage(page, route, vp) {
  return page.evaluate(
    ({ checkFoldCta, vpHeight }) => {
      const doc = document.documentElement;
      const overflowPx = Math.max(0, doc.scrollWidth - window.innerWidth);

      const imgs = Array.from(document.querySelectorAll('img'));
      const brokenImages = imgs
        .filter((img) => {
          const style = window.getComputedStyle(img);
          if (style.display === 'none' || style.visibility === 'hidden') return false;
          return !img.complete || img.naturalWidth === 0;
        })
        .map((img) => img.getAttribute('src') || img.alt || 'unknown');

      let ctaCheck = { checked: false, passed: true, reason: null };
      if (checkFoldCta) {
        const cta =
          document.querySelector('[data-hero-cta]') ||
          document.querySelector('a[href="/quickstart"]') ||
          document.querySelector('a[href="/demo"]') ||
          document.querySelector('main button[type="submit"], form button[type="submit"]');
        if (cta) {
          const r = cta.getBoundingClientRect();
          ctaCheck = {
            checked: true,
            passed: r.width > 0 && r.height > 0 && r.top >= 0 && r.bottom <= vpHeight + 2,
            top: Math.round(r.top),
            bottom: Math.round(r.bottom),
            viewportHeight: vpHeight,
          };
        }
      }

      const gridViolations = [];
      for (const container of document.querySelectorAll('.grid, [data-card-grid]')) {
        const children = Array.from(container.children).filter((el) => {
          const r = el.getBoundingClientRect();
          return r.width > 80 && r.height > 40;
        });
        if (children.length < 2) continue;
        const rows = new Map();
        for (const el of children) {
          const r = el.getBoundingClientRect();
          const rowKey = Math.round(r.top / 4) * 4;
          if (!rows.has(rowKey)) rows.set(rowKey, []);
          rows.get(rowKey).push(r.height);
        }
        for (const heights of rows.values()) {
          if (heights.length < 2) continue;
          const spread = Math.max(...heights) - Math.min(...heights);
          if (spread > 2) gridViolations.push({ spread: Math.round(spread * 10) / 10, count: heights.length });
        }
      }

      const canvasOverlapFailures = [];
      const h1 = document.querySelector('h1');
      if (h1) {
        const hr = h1.getBoundingClientRect();
        const cx = Math.min(window.innerWidth - 2, Math.max(2, hr.left + hr.width / 2));
        const cy = Math.min(window.innerHeight - 2, Math.max(2, hr.top + hr.height / 2));
        const topEl = document.elementFromPoint(cx, cy);
        if (topEl && topEl.tagName.toLowerCase() === 'canvas') {
          canvasOverlapFailures.push('canvas covers h1 center');
        }
      }

      return {
        overflowPx,
        brokenImages,
        imageCount: imgs.length,
        ctaCheck,
        gridViolations,
        canvasOverlapFailures,
      };
    },
    { checkFoldCta: vp.checkFoldCta, vpHeight: vp.height },
  );
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const webRoot = resolveWebRoot();
  const staticAudit = runStaticAudit(webRoot);

  const report = {
    timestamp: new Date().toISOString(),
    webRoot: path.relative(process.cwd(), webRoot) || '.',
    url: opts.url,
    routes: opts.routes,
    staticFindingsCount: staticAudit.findings.length,
    staticFindings: staticAudit.findings.slice(0, 50),
    warningsCount: staticAudit.warnings.length,
    warnings: staticAudit.warnings.slice(0, 50),
    appFindingsCount: staticAudit.appFindings.length,
    appFindings: staticAudit.appFindings.slice(0, 50),
    blushAssetsChecked: staticAudit.blushAssetsChecked,
    blushAssetsMissing: staticAudit.blushAssetsMissing,
    fontChecked: staticAudit.fontChecked,
    assetFailures: staticAudit.assetFailures,
    checks: [],
    passed: true,
  };

  if (opts.strictStatic && (staticAudit.findings.length > 0 || staticAudit.warnings.length > 0)) {
    report.passed = false;
  }
  if (staticAudit.assetFailures.length > 0) {
    report.passed = false;
  }

  if (!opts.staticOnly) {
    fs.mkdirSync(opts.outDir, { recursive: true });
    const pw = await loadPlaywright();
    const browser = await launchBrowser(pw);
    try {
      for (const route of opts.routes) {
        for (const vp of VIEWPORTS) {
          const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
          const page = await context.newPage();
          const consoleErrors = [];
          page.on('pageerror', (e) => consoleErrors.push(e.message));
          page.on('console', (msg) => {
            if (msg.type() === 'error') consoleErrors.push(msg.text());
          });

          const targetUrl = new URL(route, opts.url).toString();
          await page.goto(targetUrl, { waitUntil: 'networkidle', timeout: 30000 });
          await page.evaluate(async () => {
            window.scrollTo(0, document.body.scrollHeight);
            await new Promise((r) => setTimeout(r, 200));
            window.scrollTo(0, 0);
            await new Promise((r) => setTimeout(r, 150));
          });

          const metrics = await inspectPage(page, route, vp);
          const shotName = `${routeSlug(route)}--${vp.name}.png`;
          const shotPath = path.join(opts.outDir, shotName);
          await page.screenshot({ path: shotPath, fullPage: true });
          await context.close();

          const failures = [];
          if (metrics.overflowPx > 0) failures.push(`horizontal_overflow:${metrics.overflowPx}px`);
          if (metrics.brokenImages.length > 0) failures.push(`broken_images:${metrics.brokenImages.join(',')}`);
          if (metrics.ctaCheck.checked && !metrics.ctaCheck.passed) {
            failures.push(`cta_below_fold:${metrics.ctaCheck.bottom}>${metrics.ctaCheck.viewportHeight}`);
          }
          if (metrics.gridViolations.length > 0) {
            failures.push(`card_height_spread:${metrics.gridViolations.map((g) => g.spread).join(',')}`);
          }
          if (metrics.canvasOverlapFailures.length > 0) {
            failures.push(`z_order:${metrics.canvasOverlapFailures.join(',')}`);
          }
          if (opts.failOnConsoleError && consoleErrors.length > 0) {
            failures.push(`console_errors:${consoleErrors.length}`);
          }

          if (failures.length > 0) report.passed = false;
          report.checks.push({
            route,
            viewport: `${vp.width}x${vp.height}`,
            screenshot: path.relative(webRoot, shotPath),
            failures,
            consoleErrorsCount: consoleErrors.length,
            ...metrics,
          });
        }
      }
    } finally {
      await browser.close();
    }
  }

  fs.mkdirSync(opts.outDir, { recursive: true });
  const reportPath = path.join(opts.outDir, 'report.json');
  fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');

  console.log(JSON.stringify({
    passed: report.passed,
    staticFindingsCount: report.staticFindingsCount,
    warningsCount: report.warningsCount,
    appFindingsCount: report.appFindingsCount,
    blushAssetsChecked: report.blushAssetsChecked,
    blushAssetsMissing: report.blushAssetsMissing,
    fontChecked: report.fontChecked,
    checksCount: report.checks.length,
    routes: report.routes,
    reportPath: path.relative(process.cwd(), reportPath),
    assetFailures: report.assetFailures,
    failures: report.checks.filter((c) => c.failures.length > 0).map((c) => ({
      route: c.route,
      viewport: c.viewport,
      failures: c.failures,
    })),
  }, null, 2));

  if (!report.passed) process.exit(1);
}

const isDirectExecution = process.argv[1]
  ? pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url
  : false;

if (isDirectExecution) {
  main().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}

export {
  VIEWPORTS,
  APP_ROUTES,
  CANONICAL_BLUSH_ASSETS,
  REQUIRED_FONT,
  STATIC_EXCLUDES,
  resolveWebRoot,
  parseArgs,
  runStaticAudit,
  auditDirectory,
  main,
};
