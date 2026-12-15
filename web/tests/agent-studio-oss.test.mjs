// Agent Studio OSS regression guard.
//
// The self-hosted build has one Knowledge Base implementation (`/api/knowledge/*`)
// shared by `/knowledge` and `/agents/pengetahuan`, and Agent Studio panels must
// not carry leftover commercial plan copy, provider branding, or DESIGN.md
// anti-patterns.
//
// Run: node --test web/tests/agent-studio-oss.test.mjs

import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SOURCE_EXT = /\.(?:[cm]?[jt]sx?)$/;

function read(relative) {
  return fs.readFileSync(path.join(WEB_DIR, relative), 'utf8');
}

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (SOURCE_EXT.test(entry.name)) out.push(full);
  }
  return out;
}

function relative(file) {
  return path.relative(WEB_DIR, file).split(path.sep).join('/');
}

const EDITABLE_PANELS = [
  'components/agents/TemplateGallerySplitPane.tsx',
  'components/agents/GuidedAudioQueuePanel.tsx',
  'components/agents/GuidedGuardrailsPanel.tsx',
  'components/agents/GuidedWorkflowPanel.tsx',
  'components/agents/GuidedProceduresPanel.tsx',
  'components/agents/EvaluationTopicsPanel.tsx',
  'components/agents/AutomatedTestingPanel.tsx',
  'components/agents/GuidedToolsPanel.tsx',
];

// User-facing commercial/legacy wording. API payload identifiers such as
// `estimated_credits` and `credit_fee` stay intact for backend compatibility;
// word boundaries keep them out of this copy guard.
const COPY_FORBIDDEN = [
  ['ElevenLabs wording', /\bElevenLabs\b/i],
  ['dead knowledge-base endpoint', /\/api\/agents\/knowledge-base/],
  ['Starter plan wording', /\bPaket\s+Starter\b/i],
  ['Pro plan wording', /\bPaket\s+Pro\b/i],
  ['Bisnis plan wording', /\bPaket\s+Bisnis\b/i],
  ['Pro & Bisnis wording', /\bPro\s*(?:&|dan|\/)\s*Bisnis\b/i],
  ['Bisnis & Pro wording', /\bBisnis\s*(?:&|dan|\/)\s*Pro\b/i],
  ['upgrade wording', /\bUpgrade\b/i],
  ['credit wording', /\b(?:kredit|credits?)\b/i],
  ['usage unit wording', /unit pemakaian/i],
];

const DESIGN_FORBIDDEN = [
  ['raw hex color', /#[0-9a-fA-F]{3,8}\b/],
  ['raw rgb color', /\brgba?\s*\(/],
  ['transition-all', /\btransition-all\b/],
  ['heavy shadow', /\bshadow-(?:lg|xl|2xl)\b/],
  ['arbitrary shadow', /\bshadow-\[/],
  ['100vw', /\b100vw\b/],
];

test('both knowledge routes share KnowledgeWorkspace backed by /api/knowledge', () => {
  const pages = [
    ['app/(app)/knowledge/page.tsx', read('app/(app)/knowledge/page.tsx')],
    ['app/(app)/agents/pengetahuan/page.tsx', read('app/(app)/agents/pengetahuan/page.tsx')],
  ];
  const workspace = read('components/knowledge/knowledge-workspace.tsx');

  for (const [name, source] of pages) {
    assert.match(
      source,
      /from '@\/components\/knowledge\/knowledge-workspace'/,
      `${name} must import the shared KnowledgeWorkspace`,
    );
    assert.match(source, /<KnowledgeWorkspace\s*\/>/, `${name} must render <KnowledgeWorkspace />`);
    assert.doesNotMatch(source, /\/api\/agents\/knowledge-base/, `${name} still calls the dead knowledge-base API`);
    assert.doesNotMatch(source, /elevenagents-api/, `${name} must not import the Studio API client`);
  }

  assert.match(workspace, /export function KnowledgeWorkspace/, 'shared workspace component is missing');
  for (const fn of ['listDocuments', 'uploadDocuments', 'deleteDocument', 'testRetrieval']) {
    assert.match(workspace, new RegExp(`\\b${fn}\\b`), `workspace must use ${fn} from /api/knowledge`);
  }
  assert.match(workspace, /10 \* 1024 \* 1024/, '10 MB upload limit must stay');
  assert.match(workspace, /data-testid="kb-count"/, 'existing kb-count test id must stay');
  assert.match(
    workspace,
    /DIALOG_CLS = 'vn-console !bg-card sm:max-w-\[520px\]'/,
    'dialog portal console token class must stay',
  );
  assert.doesNotMatch(workspace, /knowledge-base/, 'workspace must not mention the dead endpoint');
});

test('agent studio API client no longer exports dead knowledge-base calls', () => {
  const api = read('lib/elevenagents-api.ts');
  assert.doesNotMatch(api, /\/api\/agents\/knowledge-base/);
  assert.doesNotMatch(api, /fetchKnowledgeBase|addKnowledge(?:Text|Url|File)|crawlKnowledgeUrl|deleteKnowledgeDocument|resyncKnowledgeDocument|fetchKnowledgeSize/);
  assert.doesNotMatch(api, /\bElevenLabs\b/i);
});

test('agent studio panels and API client contain no commercial or legacy ElevenLabs wording', () => {
  const files = [...walk(path.join(WEB_DIR, 'components', 'agents')), path.join(WEB_DIR, 'lib', 'elevenagents-api.ts')];
  const found = [];
  for (const file of files) {
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    lines.forEach((line, index) => {
      for (const [label, pattern] of COPY_FORBIDDEN) {
        if (pattern.test(line)) found.push(`${relative(file)}:${index + 1} [${label}] ${line.trim()}`);
      }
    });
  }
  assert.deepEqual(found, [], `commercial/legacy wording found:\n${found.join('\n')}`);
});

test('editable agent studio panels drop legacy voice-service wording', () => {
  for (const file of EDITABLE_PANELS) {
    const source = read(file);
    assert.doesNotMatch(source, /\blayanan suara\b/i, `${file}: legacy "layanan suara" wording`);
    assert.doesNotMatch(source, /\bElevenLabs\b/i, `${file}: provider brand wording`);
    assert.doesNotMatch(source, /\bOtak agen\b/i, `${file}: legacy "Otak agen" heading`);
  }
});

test('EvaluationTopicsPanel labels summaries without the provider brand', () => {
  const source = read('components/agents/EvaluationTopicsPanel.tsx');
  assert.match(source, /label: 'Conversation summaries'/);
  assert.match(source, /label: 'VoiceNow metadata'/);
  assert.doesNotMatch(source, /Dari ElevenLabs/);
});

test('GuidedAudioQueuePanel points model and voice credentials to /settings#set-model', () => {
  const source = read('components/agents/GuidedAudioQueuePanel.tsx');
  assert.match(source, /href="\/settings#set-model"/);
  assert.match(source, /variant="outline"/);
  for (const preset of ['hemat', 'seimbang', 'mendalam']) {
    assert.match(source, new RegExp(`'${preset}'`), `preset ${preset} must stay selectable`);
  }
  assert.match(source, /saveBlueprint/);
  assert.match(source, /fetchLlmPresets/);
  assert.match(source, /save\(\)/);
});

test('TemplateGallerySplitPane applies templates, refreshes agent queries, and keeps preview turns', () => {
  const source = read('components/agents/TemplateGallerySplitPane.tsx');
  assert.match(source, /applyTemplate\(detail\.template_id\)/);
  assert.match(source, /useQueryClient\(\)/);
  assert.match(source, /invalidateQueries\(\{ queryKey: qk\.agentMe\(\) \}\)/);
  assert.match(source, /router\.push\('\/agents\/alur'\)/);
  assert.match(source, /preview_turns/);
});

test('Agent Studio panel 2 renders a vertical section nav with nested flow and test views', () => {
  const source = read('components/agents/agents-nav-pane.tsx');
  assert.match(source, /export function AgentsNavPane\(\{ pathname, onNavigate \}: \{ pathname: string; onNavigate\?: \(\) => void \}\)/);
  assert.match(source, /useSearchParams\(\)/);
  assert.match(source, /<Suspense fallback=\{null\}>/);
  assert.match(source, /aria-label="Agent Studio"/);
  assert.match(source, /p-2 flex-1 overflow-y-auto/);
  assert.match(source, /data-testid="studio-publish"/);
  assert.match(source, /me\?\.dirty && !pathname\.startsWith\('\/agents\/config'\)/);
  for (const href of [
    '/agents/galeri',
    '/agents/config',
    '/agents/alur',
    '/agents/alur?view=langkah',
    '/agents/alur?view=sop',
    '/agents/alur/graf',
    '/agents/suara',
    '/agents/pengaman',
    '/agents/tools',
    '/agents/pengetahuan',
    '/agents/evaluasi',
    '/agents/uji',
    '/agents/uji?view=otomatis',
  ]) {
    assert.ok(source.includes(href), `nav pane is missing ${href}`);
  }
  assert.match(source, /pathname\.startsWith\('\/knowledge'\)/, 'Knowledge Base must stay active on /knowledge');
  assert.doesNotMatch(source, /AgentsTabs|agents-tabs|from '@\/components\/ui\/tabs'/, 'panel 2 must not render horizontal tabs');
});

test('Agent Studio layout drops header and tabs and offers a mobile-only section switcher', () => {
  const source = read('app/(app)/agents/layout.tsx');
  assert.doesNotMatch(source, /AgentStudioHeader/, 'tall studio header card must not be mounted');
  assert.doesNotMatch(source, /AgentsTabs|agents-tabs/, 'horizontal studio tabs must not be mounted');
  assert.match(source, /min-\[901px\]:hidden/);
  assert.match(source, /aria-label="Agent Studio section"/);
  assert.match(source, /router\.push\(event\.target\.value\)/);
  for (const value of [
    '/agents/galeri',
    '/agents/config',
    '/agents/alur',
    '/agents/alur?view=langkah',
    '/agents/alur?view=sop',
    '/agents/alur/graf',
    '/agents/suara',
    '/agents/pengaman',
    '/agents/tools',
    '/agents/pengetahuan',
    '/agents/evaluasi',
    '/agents/uji',
    '/agents/uji?view=otomatis',
  ]) {
    assert.ok(source.includes(`value: '${value}'`), `mobile switcher is missing ${value}`);
  }
});

test('Agent Studio flow and test pages read their view from the URL with no desktop pill row', () => {
  const alur = read('app/(app)/agents/alur/page.tsx');
  assert.match(alur, /useSearchParams\(\)/);
  assert.match(alur, /<Suspense/);
  assert.match(alur, /rawView === 'langkah' \|\| rawView === 'sop' \? rawView : 'alur'/);
  assert.match(alur, /min-\[901px\]:hidden/);
  assert.match(alur, /flex min-h-0 flex-1 flex-col[^"]*xl:h-\[calc\(100dvh-76px\)\]/);
  assert.doesNotMatch(alur, /xl:h-\[calc\(100dvh-104px\)\]/);
  assert.doesNotMatch(alur, /role="group" aria-label="Flow page view"/, 'flow view switches belong to the mobile select and panel 2');

  const uji = read('app/(app)/agents/uji/page.tsx');
  assert.match(uji, /useSearchParams\(\)/);
  assert.match(uji, /<Suspense/);
  assert.match(uji, /rawView === 'otomatis' \? 'otomatis' : 'uji'/);
  assert.match(uji, /min-\[901px\]:hidden/);
  assert.match(uji, /xl:h-\[calc\(100dvh-76px\)\]/);
  assert.doesNotMatch(uji, /aria-pressed=\{view ===/, 'desktop view pills are gone');
  assert.doesNotMatch(uji, /rounded-lg border border-\[hsl\(var\(--primary\)\)\]/, 'mode switch must not use a pill track');
});

test('Tools page renders the real HTTP tools workspace without placeholder tabs', () => {
  const source = read('app/(app)/agents/tools/page.tsx');
  assert.doesNotMatch(source, /from '@\/components\/ui\/tabs'|TabsList|TabsTrigger|TabsContent|<Tabs\b|ToolKindNotBuilt/);
  assert.match(source, /ToolsTable/);
  assert.match(source, /ToolEditor/);
  assert.match(source, /xl:grid-cols-\[minmax\(0,1fr\)_380px\]/);
  assert.match(source, /data-testid="tools-active-count"/);
  assert.match(source, /data-testid="add-tool"/);
  assert.match(source, /testId="tools-list"/);
});

test('agent studio panels and shared knowledge workspace obey DESIGN.md static rules', () => {
  const files = [
    ...walk(path.join(WEB_DIR, 'components', 'agents')),
    path.join(WEB_DIR, 'components', 'knowledge', 'knowledge-workspace.tsx'),
    path.join(WEB_DIR, 'lib', 'elevenagents-api.ts'),
  ];
  const found = [];
  for (const file of files) {
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    lines.forEach((line, index) => {
      for (const [label, pattern] of DESIGN_FORBIDDEN) {
        if (pattern.test(line)) found.push(`${relative(file)}:${index + 1} [${label}] ${line.trim()}`);
      }
    });
  }
  assert.deepEqual(found, [], `DESIGN.md static violations found:\n${found.join('\n')}`);
});
