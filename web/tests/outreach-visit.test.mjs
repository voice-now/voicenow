import test from 'node:test';
import assert from 'node:assert/strict';
import { officialLink, observeLanding, currentVisit, demoAttempt, signupVisit, clearVisit } from '../lib/outreach-visit.ts';

const token = 'A'.repeat(32);
const link = (t) => '?utm_source=wa_sales&utm_medium=call&utm_campaign=outreach&utm_content='+t;
const tab=new Map();
globalThis.window={sessionStorage:{getItem:k=>tab.get(k)??null,setItem:(k,v)=>tab.set(k,v),removeItem:k=>tab.delete(k)},location:{pathname:'/',search:link(token)}};
globalThis.document={visibilityState:'visible',prerendering:false};

test('only the scoped opaque URL is eligible, including after another campaign',()=>{
 assert.equal(officialLink(link(token)),token);
 for(const invalid of [link('someone@example.invalid'),link(token)+'&utm_content='+token,'?utm_content='+token,link('08123456789'),link(token).replace('wa_sales','support')]) assert.equal(officialLink(invalid),null);
});
test('new links and confirmed mode changes get new visits, retries reuse identifiers',()=>{
 clearVisit();let a=observeLanding('ON');assert.equal(a.token,token);assert.deepEqual(observeLanding('ON'),a);assert.equal(signupVisit(),null);
 let call=demoAttempt();assert.equal(call.visit_id,a.visit_id);assert.notEqual(call.session_id,a.visit_id);
 let b=observeLanding('OFF');assert.notEqual(b.visit_id,a.visit_id);assert.equal(signupVisit(),b.visit_id);assert.equal(call.visit_id,a.visit_id);
 window.location.search=link('B'.repeat(32));let second=observeLanding('OFF');assert.notEqual(second.visit_id,b.visit_id);
 window.location.pathname='/agents/config';assert.equal(demoAttempt(),null);window.location.pathname='/';
 document.visibilityState='hidden';assert.equal(observeLanding('OFF'),null);document.visibilityState='visible';clearVisit();assert.equal(currentVisit(),null);
});
