// Pure caption logic (web/lib/caption.ts). Run: node --test web/tests/voice-caption.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';

const WEB_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ts = createRequire(path.join(WEB_DIR, 'package.json'))('typescript');
const src = fs.readFileSync(path.join(WEB_DIR, 'lib', 'caption.ts'), 'utf8');
const js = ts.transpileModule(src, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const mod = { exports: {} };
new Function('module', 'exports', 'require', js)(mod, mod.exports, () => ({}));
const { mergeEvent, revealedText } = mod.exports;

const fold = (evts) => evts.reduce(mergeEvent, []);
const stt = (text, turn_id, partial) => ({ type: 'stt', text, turn_id, ...(partial ? { partial: true, is_interim: true } : {}) });

test('interim with stale turn_id does not overwrite the previous utterance', () => {
  const out = fold([
    stt('halo', 'turn-1', true),
    stt('halo saya', 'turn-1', true),
    stt('halo saya Budi', 'turn-1'),
    { type: 'agent', text: 'Halo Budi', turn_id: 'turn-1', partial: false },
    stt('mau', 'turn-1', true), // server still stamps the old id
    stt('mau booking', 'turn-1', true),
    stt('mau booking villa', 'turn-2'),
  ]);
  const users = out.filter((e) => e.type === 'stt').map((e) => e.text);
  assert.deepEqual(users, ['halo saya Budi', 'mau booking villa']);
});

test('interim without a prior interim appends; final without interim appends', () => {
  assert.equal(fold([stt('a', 't1'), stt('b', 't1')]).length, 2);
  assert.equal(fold([stt('a', 't1'), stt('b', 't1', true)]).length, 2);
});

test('agent partial coalesces by turn_id; empty final removes it', () => {
  const a = { type: 'agent', turn_id: 't1', partial: true, text: 'Satu.' };
  const b = { ...a, text: 'Satu. Dua.' };
  assert.deepEqual(fold([a, b]).map((e) => e.text), ['Satu. Dua.']);
  assert.equal(fold([a, { type: 'agent', turn_id: 't1', partial: false, text: '' }]).length, 0);
});

test('revealedText cuts on word boundaries', () => {
  assert.equal(revealedText('Halo apa kabar', 0), '');
  assert.equal(revealedText('Halo apa kabar', 3), '');
  assert.equal(revealedText('Halo apa kabar', 6), 'Halo');
  assert.equal(revealedText('Halo apa kabar', 9), 'Halo apa');
  assert.equal(revealedText('Halo apa kabar', 99), 'Halo apa kabar');
});

test('playout estimate keeps revealing after text-final and freezes cancellation', () => {
  const { captionFrame } = mod.exports;
  let s = { chars: 0, at: 0, loudAt: -Infinity, heard: false, stopped: false };
  const text = 'Synthetic long answer that is already text-final while audio has not started yet.';
  s = captionFrame(s, { text, now: 1000, audible: false });
  assert.equal(s.chars, 0);
  s = captionFrame(s, { text, now: 1100, audible: true });
  assert.ok(s.chars > 0 && s.chars < text.length);
  s = captionFrame(s, { text, now: 1600, audible: true });
  const heard=s.chars;
  s = captionFrame(s, { text, now: 1700, audible: false, status: 'interrupted' });
  s = captionFrame(s, { text, now: 5000, audible: true, status: 'complete' });
  assert.equal(s.chars, heard);
});

test('late user transcript inserts before its response without overwriting earlier turns', () => {
  const events=fold([
    {type:'stt',turn_id:'turn-1',text:'Earlier user'},
    {type:'agent',turn_id:'response-1',text:'Earlier answer',partial:false},
    {type:'agent',turn_id:'response-2',text:'New answer',partial:true},
    {type:'stt',turn_id:'turn-2',text:'Late user final',before_response_turn_id:'response-2'},
  ]);
  assert.deepEqual(events.filter(e=>e.type==='stt').map(e=>e.text),['Earlier user','Late user final']);
  assert.ok(events.findIndex(e=>e.turn_id==='turn-2')<events.findIndex(e=>e.turn_id==='response-2'));
});

test('playout arriving before a late text final retains cancellation', () => {
  const out=fold([
    {type:'playout',turn_id:'response-late',status:'interrupted'},
    {type:'agent',turn_id:'response-late',text:'Synthetic late final',partial:false},
  ]);
  assert.equal(out.length,1);
  assert.equal(out[0].playout_status,'interrupted');
});

test('interrupted stays terminal across late complete and text with an explicit status', () => {
  const out=fold([
    {type:'agent',turn_id:'response-1',text:'Synthetic spoken prefix and cancelled continuation.',partial:false},
    {type:'playout',turn_id:'response-1',status:'interrupted'},
    {type:'agent',turn_id:'response-2',text:'Synthetic new response',partial:true},
    {type:'playout',turn_id:'response-1',status:'complete'},
    {type:'agent',turn_id:'response-1',text:'Synthetic spoken prefix and cancelled continuation.',partial:false,playout_status:'complete'},
  ]);
  assert.equal(out.find(e=>e.turn_id==='response-1').playout_status,'interrupted');
  assert.equal(out.find(e=>e.turn_id==='response-2').text,'Synthetic new response');
});

test('silence pauses the estimate after hangover and later audio resumes it', () => {
  const {captionFrame}=mod.exports;
  let s={chars:0,at:0,loudAt:-Infinity,heard:false,stopped:false};
  const text='Synthetic words '.repeat(20);
  for(let t=100;t<=1000;t+=100)s=captionFrame(s,{text,now:t,audible:true});
  for(let t=1100;t<=1500;t+=100)s=captionFrame(s,{text,now:t,audible:false});
  const paused=s.chars;
  s=captionFrame(s,{text,now:2500,audible:false});assert.equal(s.chars,paused);
  s=captionFrame(s,{text,now:2600,audible:true});assert.ok(s.chars>paused);
});

test('a stale agent turn without playout status never hijacks later turns', () => {
  const { captionTurn } = mod.exports;
  // response-1 was superseded on the server: its playout status never arrives.
  const speech = fold([
    { type: 'stt', turn_id: 'turn-1', text: 'Saya punya bengkel' },
    { type: 'agent', turn_id: 'response-1', text: 'Bengkel biasanya', partial: true },
    { type: 'stt', turn_id: 'turn-2', text: 'Harganya berapa?' },
    { type: 'agent', turn_id: 'response-2', text: 'Starter lima ratus', partial: false },
    { type: 'playout', turn_id: 'response-2', status: 'complete' },
    { type: 'stt', turn_id: 'turn-3', text: 'Privasinya bagaimana?' },
  ]);
  assert.equal(captionTurn(speech).cur.text, 'Privasinya bagaimana?');
  const answering = fold([...speech, { type: 'agent', turn_id: 'response-3', text: 'Audio tidak direkam', partial: true }]);
  const { cur, held } = captionTurn(answering);
  assert.equal(cur.turn_id, 'response-3');
  assert.equal(held, 'Privasinya bagaimana?'); // shown until the first agent word is audible
});

test('a playing agent turn stays current over a placeholder after it', () => {
  const { captionTurn } = mod.exports;
  const speech = fold([
    { type: 'stt', turn_id: 'turn-1', text: 'Halo' },
    { type: 'agent', turn_id: 'response-1', text: 'Halo juga', partial: false },
    { type: 'playout', turn_id: 'response-2', status: 'complete' }, // tool-only response: empty text
  ]);
  assert.equal(captionTurn(speech).cur.turn_id, 'response-1');
});

test('complete without any measured audio still reveals after the grace', () => {
  const { captionFrame, UNHEARD_COMPLETE_MS } = mod.exports;
  const text = 'Jawaban yang suaranya tidak terukur meter browser.';
  let s = { chars: 0, at: 0, loudAt: -Infinity, heard: false, stopped: false };
  s = captionFrame(s, { text, now: 1000, audible: false, status: 'complete' });
  assert.equal(s.chars, 0); // server drained can precede browser playout
  s = captionFrame(s, { text, now: 1000 + UNHEARD_COMPLETE_MS - 1, audible: false, status: 'complete' });
  assert.equal(s.stopped, false);
  s = captionFrame(s, { text, now: 1000 + UNHEARD_COMPLETE_MS, audible: false, status: 'complete' });
  assert.equal(s.chars, text.length);
});
