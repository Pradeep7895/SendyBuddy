import test from 'node:test';
import assert from 'node:assert/strict';
import { canDeleteLocal, confirmedIds, summarizeOutcomes } from '../src/mailboxOutcomes.js';
import { moveToTrash, restoreEmail, deletePermanently, clearClientSession } from '../src/services/api.js';

test('partial batches keep unconfirmed messages and retry only eligible failures', () => {
  const result = {outcomes: [
    {email_id:'a',status:'confirmed',folders:['sent'],retryable:false},
    {email_id:'b',status:'unconfirmed',retryable:true},
    {email_id:'c',status:'rejected',retryable:false}
  ]};
  assert.deepEqual(['a','b','c'].filter(id => !confirmedIds(result).has(id)), ['b','c']);
  assert.deepEqual(summarizeOutcomes(result), {confirmed:1,unresolved:2,retryIds:['b'],folders:['sent']});
  assert.deepEqual([...confirmedIds(null)], []);
});

test('Gmail IDs and unverified ID prefixes never enable local deletion', () => {
  assert.equal(canDeleteLocal({id:'db-123'}), false);
  assert.equal(canDeleteLocal({id:'gmail'}), false);
  assert.equal(canDeleteLocal({id:'db-123',can_delete_local:true}), true);
});

test('mailbox APIs preserve per-item outcomes and request native restore', async () => {
  clearClientSession();
  globalThis.window = new EventTarget();
  const requests=[];
  const result={status:'partial',outcomes:[{email_id:'a',status:'unconfirmed',retryable:true}]};
  globalThis.fetch=async (url, options) => {
    requests.push({url,body:JSON.parse(options.body)});
    return Response.json(result);
  };
  assert.deepEqual(await moveToTrash(['a']),result);
  assert.deepEqual(await restoreEmail(['a']),result);
  assert.deepEqual(await deletePermanently(['a']),result);
  assert.deepEqual(requests[1].body,{email_ids:['a'],target_folder:'original'});
});
