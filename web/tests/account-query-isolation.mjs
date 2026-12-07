// Exercises the QueryClient cancellation/isolation primitive used by AccountQueryScope.
// Auth subscription and React rendering are separately verified in the browser fixture.
import assert from 'node:assert/strict';
import { QueryClient, QueryObserver } from '@tanstack/react-query';

const makeClient = () => new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 8000 } } });
const clientA = makeClient();
let releaseA;
const delayedA = new Promise((resolve) => { releaseA = resolve; });
const observerA = new QueryObserver(clientA, { queryKey: ['ticket', '1'], queryFn: () => delayedA });
const unsubscribeA = observerA.subscribe(() => {});
const pendingA = observerA.refetch();
await clientA.cancelQueries();
clientA.clear();
const clientB = makeClient();
const observerB = new QueryObserver(clientB, { queryKey: ['ticket', '1'], queryFn: async () => 'Ticket B only' });
const unsubscribeB = observerB.subscribe(() => {});
await observerB.refetch();
assert.equal(observerB.getCurrentResult().data, 'Ticket B only');
releaseA('Ticket A only');
await pendingA;
await new Promise((resolve) => setTimeout(resolve, 0));
assert.equal(observerB.getCurrentResult().data, 'Ticket B only');
assert.equal(clientB.getQueryData(['ticket', '1']), 'Ticket B only');
assert.equal(clientA.getQueryData(['ticket', '1']), undefined);
unsubscribeA();
unsubscribeB();
clientB.clear();
console.log('PASS: late A response does not populate B client');
