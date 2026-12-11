#!/usr/bin/env node
/**
 * VoiceNow UI Gate (`scripts/ui-gate.mjs`)
 *
 * Deterministic visual & DOM verification gate across 4 viewports:
 * 390x844, 604x900, 1024x768, 1440x900.
 *
 * Checks:
 *  1. Zero horizontal overflow (`scrollWidth <= innerWidth`)
 *  2. Primary CTA (`[data-hero-cta], a[href="/quickstart"], a[href="/demo"], button[type="submit"]`) visible above fold on 390x844 & 604x900
 *  3. Card grid row height spread <= 2px (for visible multi-card grids)
 *  4. All visible `<img>` elements have `complete && naturalWidth > 0` after full scroll
 *  5. Background `<canvas>` / wave layers stay behind foreground headings & CTAs (z-order probe)
 *  6. Static audit of `components/` for raw `#hex` / `rgb(` / `shadow-[...]` / `transition: all`
 *  7. Saves JSON report + baseline PNG screenshots per route & viewport
 *
 * Usage:
 *   node scripts/ui-gate.mjs --url http://127.0.0.1:3001 --routes /login,/signup
 *   node scripts/ui-gate.mjs --static-only
 */

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const VIEWPORTS = [
  { name: '390', width: 390, height: 844, checkFoldCta: true },
  { name: '604', width: 604, height: 900, checkFoldCta: true },
  { name: '1024', width: 1024, height: 768, checkFoldCta: false },
  { name: '1440', width: 1440, height: 900, checkFoldCta: false },
];

function parseArgs(argv) {
  const hasMarketing = fs.existsSync(path.resolve(process.cwd(), 'app/(marketing)/page.tsx'));
  const hasBookingOnboarding = fs.existsSync(path.resolve(process.cwd(), 'src/app/onboarding/page.tsx'));
  const defaultRoutes = hasMarketing ? '/,/demo,/quickstart,/login' : hasBookingOnboarding ? '/login,/onboarding' : '/login,/signup';
  const defaultPort = hasMarketing ? '3000' : hasBookingOnboarding ? '3100' : '3001';
  const opts = {
    url: process.env.UI_GATE_URL || `http://127.0.0.1:${defaultPort}`,
    routes: (process.env.UI_GATE_ROUTES || defaultRoutes).split(',').filter(Boolean),
    outDir: path.resolve(process.cwd(), 'tests/baselines/ui-gate'),
    staticOnly: false,
    strictStatic: false,
    failOnConsoleError: false,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const a = argv[i];
    if (a === '--url' && argv[i + 1]) opts.url = argv[++i];
    else if (a === '--routes' && argv[i + 1]) opts.routes = argv[++i].split(',').filter(Boolean);
    else if (a === '--out-dir' && argv[i + 1]) opts.outDir = path.resolve(process.cwd(), argv[++i]);
    else if (a === '--static-only') opts.staticOnly = true;
    else if (a === '--strict-static') opts.strictStatic = true;
    else if (a === '--fail-console') opts.failOnConsoleError = true;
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

function runStaticAudit(webRoot) {
  const srcComp = path.join(webRoot, 'src', 'components');
  const compDir = fs.existsSync(srcComp) ? srcComp : path.join(webRoot, 'components');
  const files = walkFiles(compDir, ['.tsx', '.ts', '.css']);
  const findings = [];
  const hexOrRgb = /#(?:[0-9a-fA-F]{3,8})\b|\brgba?\s*\(/;
  const arbShadow = /\bshadow-\[/;
  const transAll = /\btransition-all\b|transition\s*:\s*all\b/;
  const vw100 = /\b100vw\b/;

  for (const file of files) {
    const rel = path.relative(webRoot, file);
    if (rel.includes('aether-ribbon-mesh') || rel.includes('voice-orb')) continue;
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    lines.forEach((line, idx) => {
      const trimmed = line.trim();
      if (trimmed.startsWith('//') || trimmed.startsWith('*')) return;
      if (hexOrRgb.test(line)) findings.push({ rule: 'no-literal-color', file: rel, line: idx + 1 });
      if (arbShadow.test(line)) findings.push({ rule: 'no-arbitrary-shadow', file: rel, line: idx + 1 });
      if (transAll.test(line)) findings.push({ rule: 'no-transition-all', file: rel, line: idx + 1 });
      if (vw100.test(line)) findings.push({ rule: 'no-100vw', file: rel, line: idx + 1 });
    });
  }
  return findings;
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
  const webRoot = process.cwd();
  const staticFindings = runStaticAudit(webRoot);

  const report = {
    timestamp: new Date().toISOString(),
    url: opts.url,
    routes: opts.routes,
    staticFindingsCount: staticFindings.length,
    staticFindings: staticFindings.slice(0, 50),
    checks: [],
    passed: true,
  };

  if (opts.strictStatic && staticFindings.length > 0) {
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
    checksCount: report.checks.length,
    reportPath: path.relative(webRoot, reportPath),
    failures: report.checks.filter((c) => c.failures.length > 0).map((c) => ({
      route: c.route,
      viewport: c.viewport,
      failures: c.failures,
    })),
  }, null, 2));

  if (!report.passed) process.exit(1);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
