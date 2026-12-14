/**
 * `/start/*` shell and layout contract.
 *
 * The first-run flow is one full-viewport Crisp Light Zinc stage: a 56px top
 * bar, one white sheet, and a low wave strip. This file pins that shape — the
 * retired split aside, the optional four-step strip (a redirect-only screen
 * shows no progress), the Light Zinc surface tokens, and the wider step grids.
 *
 * Run: cd web && node --test web/tests/start-shell-layout.test.mjs
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const ts = require('typescript');
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function read(relative) {
  return readFileSync(path.join(ROOT, relative), 'utf8');
}

function load(relative, imports = {}) {
  const filename = path.join(ROOT, relative);
  const source = readFileSync(filename, 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, (id) => {
    if (id in imports) return imports[id];
    if (id.startsWith('.')) return load(path.relative(ROOT, path.resolve(path.dirname(filename), id)), imports);
    return require(id);
  });
  return evaluated.exports;
}

const dict = {
  onboarding: {
    start: {
      step1: 'Step 1',
      stepTemplate: 'Step 2',
      stepModel: 'Step 3',
    },
  },
  common: { nav: { items: { whatsapp: 'Channels & Meta' } } },
};

const shellUi = {
  'next/link': { default: ({ children, ...props }) => React.createElement('a', props, children) },
  '@/components/auth/auth-brand': {
    AuthBrand: () => React.createElement('div', { 'data-brand': '' }, 'VoiceNow'),
  },
  '@/components/start/start-waves': {
    StartWaves: ({ className }) => React.createElement('div', { 'data-waves': '', className }),
  },
  '@/lib/i18n/use-t': { useT: () => ({ locale: 'en', t: dict }) },
  '@/lib/utils': { cn: (...values) => values.filter(Boolean).join(' ') },
};

const { StartShell } = load('components/start/start-shell.tsx', shellUi);

function renderShell(props) {
  return renderToStaticMarkup(
    React.createElement(
      StartShell,
      { title: 'Sheet title', ...props },
      React.createElement('p', null, 'Step body'),
    ),
  );
}

/** The sheet is the only element carrying the card radius token. */
function sheetClass(markup) {
  const match = markup.match(/class="([^"]*rounded-\[var\(--radius-card\)\][^"]*)"/);
  assert.ok(match, 'the sheet with the card radius is missing');
  return match[1];
}

// ---------------------------------------------------------------------------
// Stage, top bar and progress strip
// ---------------------------------------------------------------------------

test('the shell drops the split aside and keeps the light stage tokens', () => {
  const source = read('components/start/start-shell.tsx');
  assert.doesNotMatch(source, /AuthAside/);
  assert.doesNotMatch(source, /setupNote|footnote=/);
  assert.doesNotMatch(source, /max-w-\[400px\]/);
  assert.match(source, /min-h-dvh/);
  assert.match(source, /overflow-x-clip/);
  assert.match(source, /bg-\[hsl\(var\(--background\)\)\]/);
  assert.match(source, /h-14 border-b border-border bg-card/);
  assert.match(source, /StartWaves/);
  assert.match(source, /h-40 opacity-20/);
  assert.match(source, /max-w-4xl/);
  assert.match(source, /max-w-5xl/);
  assert.match(source, /max-w-6xl/);
  assert.match(source, /tabular-nums/);
  assert.doesNotMatch(source, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(source, /\brgba?\s*\(/);
  assert.doesNotMatch(source, /\bshadow-(?:lg|xl|2xl)\b|shadow-\[/);
  assert.doesNotMatch(source, /\btransition-all\b/);
  assert.doesNotMatch(source, /\b100vw\b/);
});

test('a step renders the top bar and a four-step strip with backward links only', () => {
  const markup = renderShell({ stepLabel: 'Step 2', lead: 'Pick one', footer: React.createElement('button', null, 'Continue') });
  assert.match(markup, /data-step-label="Step 2"/);
  assert.match(markup, /data-testid="start-progress"/);
  assert.match(markup, /<ol[^>]*data-testid="start-progress"/);
  assert.match(markup, /aria-current="step"/);
  // Step 1 is behind step 2, so it is the only clickable step.
  assert.match(markup, /href="\/start"/);
  assert.doesNotMatch(markup, /href="\/start\/template"/);
  assert.doesNotMatch(markup, /href="\/start\/model"/);
  assert.doesNotMatch(markup, /href="\/start\/whatsapp"/);
  // All four labels come from existing copy; nothing new is invented.
  assert.match(markup, /Step 1/);
  assert.match(markup, /Step 2/);
  assert.match(markup, /Step 3/);
  assert.match(markup, /Channels &amp; Meta/);
  // Sheet content and footer are rendered inside the one sheet.
  assert.match(markup, /Step body/);
  assert.match(markup, /Continue/);
  assert.match(markup, /rounded-\[var\(--radius-card\)\] border border-border bg-card/);
});

test('the active step is the teal chip and later steps stay non-clickable', () => {
  const markup = renderShell({ activeStep: 4 });
  assert.match(markup, /data-testid="start-progress"/);
  assert.match(markup, /aria-current="step"/);
  assert.match(markup, /border-primary bg-accent font-medium text-primary/);
  // Steps 1..3 are behind step 4 and therefore link back to their routes.
  assert.match(markup, /href="\/start"/);
  assert.match(markup, /href="\/start\/template"/);
  assert.match(markup, /href="\/start\/model"/);
  assert.doesNotMatch(markup, /href="\/start\/whatsapp"/);
});

test('a redirect-only screen renders no progress strip', () => {
  const markup = renderShell({ lead: 'Nothing is saved on this page' });
  assert.match(markup, /data-step-label=""/);
  assert.doesNotMatch(markup, /data-testid="start-progress"/);
  assert.doesNotMatch(markup, /aria-current="step"/);
  assert.doesNotMatch(markup, /href="\/start"/);
  // The consent page is the real caller of this branch and passes no step.
  const consent = read('app/(auth)/start/consent/page.tsx');
  assert.doesNotMatch(consent, /stepLabel/);
  assert.doesNotMatch(consent, /activeStep/);
});

test('size maps to 896, 1024 and 1152px sheets while legacy wide stays 1152px', () => {
  assert.match(sheetClass(renderShell()), /max-w-4xl/);
  assert.match(sheetClass(renderShell({ size: 'default' })), /max-w-4xl/);
  assert.match(sheetClass(renderShell({ size: 'wide' })), /max-w-5xl/);
  assert.match(sheetClass(renderShell({ size: 'full' })), /max-w-6xl/);
  assert.match(sheetClass(renderShell({ wide: true })), /max-w-6xl/);
  assert.match(sheetClass(renderShell({ wide: true, size: 'wide' })), /max-w-5xl/);
});

// ---------------------------------------------------------------------------
// Light Zinc tokens
// ---------------------------------------------------------------------------

function onboardBlock(css) {
  const blocks = [...css.matchAll(/\.vn-onboard\s*\{([\s\S]*?)\}/g)].map((match) => match[1]);
  const found = blocks.find((block) => /--background\s*:/.test(block));
  assert.ok(found, 'the .vn-onboard token block is missing');
  return found;
}

function declare(block, name) {
  const match = block.match(new RegExp(`--${name}\\s*:\\s*([^;]+);`));
  assert.ok(match, `--${name} is not declared in .vn-onboard`);
  return match[1].replace(/\s+/g, ' ').trim();
}

test('the onboarding scope carries the Crisp Light Zinc + teal palette', () => {
  const block = onboardBlock(read('app/globals.css'));
  const zinc = {
    background: '240 4.8% 95.9%',
    surface: '0 0% 98%',
    card: '0 0% 100%',
    foreground: '240 10% 3.9%',
    secondary: '240 4.8% 95.9%',
    'secondary-foreground': '240 5.3% 26.1%',
    muted: '240 4.8% 95.9%',
    'muted-foreground': '240 3.8% 38%',
    border: '240 5.9% 90%',
    input: '240 5% 83.9%',
    primary: '175.3 77.4% 26.1%',
    accent: '165.9 81% 95.9%',
    'accent-foreground': '175.3 77.4% 26.1%',
    ring: '175.3 77.4% 26.1%',
  };
  for (const [name, value] of Object.entries(zinc)) {
    assert.equal(declare(block, name), value, `--${name} drifted from the Crisp Light Zinc palette`);
  }
  // The split-auth and status systems keep their own tokens.
  for (const kept of ['vn-aside-gradient', 'brand', 'brand-strong', 'success', 'warning', 'danger', 'info', 'radius-card', 'space-4']) {
    assert.ok(block.includes(`--${kept}:`), `--${kept} must stay declared`);
  }
});

test('the stage wave is clipped to a low strip and the CSS stays overflow-x safe', () => {
  const css = read('app/globals.css');
  assert.match(css, /\.vn-onboard \.start-waves\.vn-start-waves\s*\{[^}]*position: absolute;[^}]*height: 10rem;[^}]*opacity: 0\.2;/);
  const stripped = css.replace(/\/\*[\s\S]*?\*\//g, '');
  assert.doesNotMatch(stripped, /transition:\s*all\b/i);
  assert.doesNotMatch(stripped, /\b100vw\b/i);
  assert.doesNotMatch(stripped, /overflow-x:\s*hidden/i);
  assert.match(stripped, /overflow-x:\s*clip/);
});

// ---------------------------------------------------------------------------
// Step 1 — business basics
// ---------------------------------------------------------------------------

test('step 1 uses a 3-column vertical grid and a clean companion illustration', () => {
  const page = read('app/(auth)/start/page.tsx');
  assert.match(page, /grid grid-cols-1 gap-2\.5 sm:grid-cols-2 lg:grid-cols-3/);
  assert.match(page, /fields\.verticals\[id\]\.label/);
  assert.doesNotMatch(page, /businessLead/);
  assert.doesNotMatch(page, /verticals\[id\]\.desc/);
  // No 50/50 shell split survives in the page body.
  assert.doesNotMatch(page, /lg:grid-cols-2/);
  assert.match(page, /max-w-lg/);
  assert.match(page, /ConsoleIllustration kind="start"/);
  assert.match(page, /hidden md:flex md:items-center md:justify-center md:pt-4/);
});

test('step 1 tiles carry focus, active and disabled states', () => {
  const page = read('app/(auth)/start/page.tsx');
  assert.match(page, /focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2/);
  assert.match(page, /has-\[:focus-visible\]:outline-none has-\[:focus-visible\]:ring-2 has-\[:focus-visible\]:ring-ring has-\[:focus-visible\]:ring-offset-2/);
  assert.match(page, /active:scale-\[0\.99\]/);
  assert.match(page, /disabled:pointer-events-none disabled:opacity-50/);
  assert.doesNotMatch(page, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(page, /\brgba?\s*\(/);
  assert.doesNotMatch(page, /\bshadow-(?:lg|xl|2xl)\b|shadow-\[/);
  assert.doesNotMatch(page, /\btransition-all\b/);
  assert.doesNotMatch(page, /\b100vw\b/);
});

// ---------------------------------------------------------------------------
// Step 2 — template
// ---------------------------------------------------------------------------

test('step 2 uses the default 896px shell and a two-column template grid', () => {
  const page = read('app/(auth)/start/template/page.tsx');
  assert.match(page, /<StartShell/);
  assert.doesNotMatch(page, /size="wide"|size='wide'|\bwide\b/);
  assert.match(page, /grid grid-cols-1 gap-3 sm:grid-cols-2/);
  assert.match(page, /max-w-md/);
  assert.match(page, /\{label\.name\}/);
  assert.doesNotMatch(page, /\{label\.desc\}/);
  assert.doesNotMatch(page, /start-draft-contents|templateIncludes|start-phone-help|templatePhoneHelp/);
  assert.match(page, /notes\.length > 0/);
  assert.match(page, /randomUuid\(\)/);
});

test('step 2 tiles and controls carry focus, active and disabled states', () => {
  const page = read('app/(auth)/start/template/page.tsx');
  assert.match(page, /focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2/);
  assert.match(page, /has-\[:focus-visible\]:outline-none has-\[:focus-visible\]:ring-2 has-\[:focus-visible\]:ring-ring has-\[:focus-visible\]:ring-offset-2/);
  assert.match(page, /active:scale-\[0\.99\]/);
  assert.match(page, /disabled:pointer-events-none disabled:opacity-50/);
  assert.doesNotMatch(page, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(page, /\brgba?\s*\(/);
  assert.doesNotMatch(page, /\bshadow-(?:lg|xl|2xl)\b|shadow-\[/);
  assert.doesNotMatch(page, /\btransition-all\b/);
  assert.doesNotMatch(page, /\b100vw\b/);
});

// ---------------------------------------------------------------------------
// Step 4 — WhatsApp
// ---------------------------------------------------------------------------

test('step 4 keeps the wide shell, the progress strip, the exact flow props, and zero-CLS containers', () => {
  const page = read('app/(auth)/start/whatsapp/page.tsx');
  assert.match(page, /<StartShell/);
  assert.match(page, /size="wide"/);
  assert.match(page, /\bwide\b/);
  assert.match(page, /activeStep=\{4\}/);
  assert.match(page, /<ConnectFlow fromStart embedded declineTo="\/start\/model" \/>/);
  assert.match(page, /<Link\s+href="\/start\/model"/);
  assert.doesNotMatch(page, /lead=|whatsappLead/);
  assert.doesNotMatch(page, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(page, /\brgba?\s*\(/);

  const flow = read('components/onboarding/connect-flow.tsx');
  assert.match(flow, /w-full min-h-\[360px\]/);
  assert.match(flow, /sm:min-h-\[420px\]/);
  assert.doesNotMatch(flow, /className="btn/);

  const wizard = read('components/onboarding/connect-wizard.tsx');
  assert.match(wizard, /sm:min-h-\[420px\]/);
  assert.match(wizard, /sm:min-h-\[360px\]/);
  assert.match(wizard, /min-h-10/);

  const appCheck = read('components/onboarding/connect-app-check.tsx');
  assert.match(appCheck, /aspect-\[266\/400\]/);
  assert.match(appCheck, /items-center justify-center/);
  assert.match(appCheck, /text-lg font-semibold/);

  const account = read('components/onboarding/connect-account.tsx');
  assert.match(account, /min-h-\[168px\]/);

  const webhook = read('components/onboarding/connect-link-webhook.tsx');
  assert.match(webhook, /min-h-\[180px\]/);
});
