import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const require = createRequire(import.meta.url);
function load(path, imports = {}) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022,
  } });
  const evaluated = { exports: {} };
  Function('module', 'exports', 'require', outputText)(evaluated, evaluated.exports, id => imports[id] ?? require(id));
  return evaluated.exports;
}
const copy = load('../lib/i18n/dictionaries/meta-signup.ts');
function render(locale, status) {
  const { MetaSignup } = load('../components/integrations/meta-signup.tsx', {
    '@/lib/i18n/use-t': { useT: () => ({ locale }) },
    '@/lib/i18n/dictionaries/meta-signup': copy,
    '@/components/ui/button': { Button: 'button' }, '@/lib/api': {}, '@/lib/meta-signup-events': {},
    '@tanstack/react-query': { useQuery: () => ({ data: status }), useQueryClient: () => ({ invalidateQueries() {} }) },
  });
  return renderToStaticMarkup(React.createElement(MetaSignup));
}
test('the approval gate and the connected account render in the selected language', () => {
  assert.match(render('en', {available: false}), /waiting for Meta Tech Provider approval/);
  assert.match(render('id', {available: false}), /menunggu persetujuan/);
  const html = render('en', {available:true,bound:true,checks: {
    permissions:{whatsapp_business_management:true},subscribed:false,calling:'DISABLED',phone_status:'PENDING',
  }});
  for (const label of ['Management permission','Granted','Not subscribed','Register the Cloud API number',
    'View message templates','Calling is disabled']) assert.ok(html.includes(label), label);
  assert.doesNotMatch(html,/Izin|Belum|Daftar|Periksa|panggilan/);
});
test('dialog events and provider failures have an English message', () => {
  assert.match(copy.metaSignupError('incomplete','en'), /Select Finish/i);
  assert.equal(copy.metaSignupError('PIN harus enam digit.','en'),'Enter a six-digit PIN.');
  assert.equal(copy.metaSignupError('PIN harus enam digit.','id'),'PIN harus enam digit.');
  assert.match(copy.metaSignupError('unexpected error','en'), /Check the status/);
});
