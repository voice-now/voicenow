import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

const source = readFileSync(new URL('../lib/meta-signup-events.ts', import.meta.url), 'utf8');
const {outputText} = ts.transpileModule(source, {compilerOptions: {module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}});
const {readSignupEvent} = await import('data:text/javascript;base64,'+Buffer.from(outputText).toString('base64'));
const asset = {type:'WA_EMBEDDED_SIGNUP',event:'FINISH',data:{waba_id:'12345',phone_number_id:'67890'}};
const coexistence = {...asset, event:'FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING'};

test('accepts asset events only from explicit HTTPS Meta origins', () => {
  for (const payload of [asset, coexistence]) {
    assert.equal(readSignupEvent('https://www.facebook.com', JSON.stringify(payload)).kind, 'assets');
    assert.equal(readSignupEvent('https://www.facebook.com', payload).kind, 'assets');
    for (const origin of ['http://www.facebook.com','https://lookalikefacebook.com','https://www.facebook.com.evil.test',
      'https://www.facebook.com:9000','https://unrelated.facebook.com','null']) {
      assert.equal(readSignupEvent(origin, payload), null);
    }
  }
});

test('both onboarding paths carry their own event name and asset ids', () => {
  for (const event of ['FINISH','FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING']) {
    assert.deepEqual(readSignupEvent('https://business.facebook.com', {...asset, event}), {
      kind:'assets', assets:{event, waba_id:'12345', phone_number_id:'67890'},
    });
  }
});

test('does not confuse incomplete or cancelled flows with a finished onboarding', () => {
  const origin='https://web.facebook.com';
  assert.equal(readSignupEvent(origin, {...asset,event:'FINISH_ONLY_WABA'}).kind,'unsupported');
  assert.equal(readSignupEvent(origin, {...asset,event:'FINISH_WHATSAPP_BUSINESS_APP'}).kind,'unsupported');
  assert.equal(readSignupEvent(origin, {...asset,event:'CANCEL'}).kind,'cancel');
  assert.equal(readSignupEvent(origin, {...asset,event:'ERROR'}).kind,'error');
  assert.equal(readSignupEvent(origin, {...asset,data:{waba_id:'12345'}}).kind,'unsupported');
  assert.equal(readSignupEvent(origin, {type:'unrelated', event:'FINISH'}),null);
});

test('malformed payloads are ignored instead of becoming a signup result', () => {
  const origin='https://business.facebook.com';
  assert.equal(readSignupEvent(origin, '{not json'), null);
  assert.equal(readSignupEvent(origin, null), null);
  assert.equal(readSignupEvent(origin, {...coexistence,data:{waba_id:'abc',phone_number_id:'67890'}}).kind,'unsupported');
  assert.equal(readSignupEvent(origin, {...coexistence,data:{}}).kind,'unsupported');
});
