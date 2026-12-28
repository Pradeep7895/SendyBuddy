import assert from 'node:assert/strict';
import test from 'node:test';
import { clearClientSession, getAuthUrl, getUserProfile, sendEmail, logoutUser, fetchEmails, SESSION_MARKER_KEY, processEmail, reviewAIAction } from '../src/services/api.js';

test('authenticated API requests carry the CSRF token and invalidate it on logout', async () => {
  clearClientSession();
  globalThis.window = new EventTarget();
  const storage = new Map();
  window.localStorage = {
    setItem: (key, value) => storage.set(key, value),
    getItem: (key) => storage.get(key),
    removeItem: (key) => storage.delete(key)
  };
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    const result = url === '/auth/profile'
      ? { authenticated: true, csrf_token: 'test-csrf-token', session_marker: 'test-session-marker' }
      : { status: 'success' };
    return Response.json(result);
  };

  await getAuthUrl();
  assert.equal(requests.at(-1).options.method, 'POST');
  await getUserProfile();
  assert.equal(storage.get(SESSION_MARKER_KEY), 'test-session-marker');
  await fetchEmails();
  await fetchEmails('sent', false, 'g:abc+/=');
  assert.equal(new URL(requests.at(-1).url, 'http://localhost').searchParams.get('cursor'), 'g:abc+/=');
  assert.equal(requests.at(-1).options.headers.get('X-CSRF-Token'), 'test-csrf-token');
  await sendEmail({ to: 'safe@example.invalid', subject: 'Test', body: 'Test' });
  assert.equal(requests.at(-1).options.headers.get('X-CSRF-Token'), 'test-csrf-token');
  assert.equal(requests.at(-1).options.credentials, 'same-origin');
  await logoutUser();
  assert.equal(storage.has(SESSION_MARKER_KEY), false);
  assert.equal(requests.at(-1).options.headers.get('X-CSRF-Token'), 'test-csrf-token');
  await sendEmail({});
  assert.equal(requests.at(-1).options.headers.get('X-CSRF-Token'), null);
});

test('API rejects an expired session and notifies the application', async () => {
  clearClientSession();
  globalThis.window = new EventTarget();
  let expired = false;
  window.addEventListener('sendybuddy:session-expired', () => { expired = true; });
  globalThis.fetch = async () => Response.json({ detail: 'Authentication required.' }, { status: 401 });
  await assert.rejects(sendEmail({}), /Authentication required/);
  assert.equal(expired, true);
});

test('analysis submits only the selected email ID and approval submits only confirmation', async () => {
  clearClientSession();
  globalThis.window = new EventTarget();
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, body: options.body });
    return Response.json({ status: 'pending' });
  };
  await processEmail({ id: 'owned-email', body: 'untrusted body', auto_send: true });
  assert.equal(requests[0].url, '/auth/status');
  assert.deepEqual(JSON.parse(requests[1].body), { email_id: 'owned-email', external_ai_consent: false });
  await reviewAIAction('proposal-id', 'approve');
  assert.equal(requests[2].url, '/api/ai-actions/proposal-id/approve');
  assert.deepEqual(JSON.parse(requests[2].body), { confirmed: true });
  await reviewAIAction('proposal-id', 'dismiss');
  assert.equal(requests[3].url, '/api/ai-actions/proposal-id/dismiss');
  assert.equal(requests[3].body, undefined);
});

test('send transmits binary attachments and enforces the total file limit', async () => {
  globalThis.window = new EventTarget();
  let calls = 0;
  globalThis.fetch = async (url, options) => {
    calls++;
    const [attachment] = JSON.parse(options.body).attachments;
    assert.deepEqual(attachment, { name: 'report.bin', content: 'AP8=' });
    return Response.json({ status: 'sent' });
  };
  await sendEmail({ attachments: [new File([Uint8Array.of(0, 255)], 'report.bin')] });
  await assert.rejects(sendEmail({ attachments: [{ size: 10485761 }] }), /10 MiB/);
  assert.equal(calls, 1);
});


test('rate limits display the retry window without retrying the request', async () => {
  let calls = 0;
  globalThis.fetch = async () => {
    calls++;
    return Response.json({}, { status: 429, headers: { 'Retry-After': '23' } });
  };
  await assert.rejects(fetchEmails(), /23 seconds/);
  assert.equal(calls, 1);
});

test('uncertain sends are never retried by the browser', async () => {
  clearClientSession();
  globalThis.window = new EventTarget();
  let calls = 0;
  window.confirm = () => { throw new Error('Unknown outcomes must not offer a resend'); };
  globalThis.fetch = async () => {
    calls++;
    return Response.json({ detail: { code: 'send_unresolved', status: 'unknown', message: 'Check Delivery status.' } }, { status: 409 });
  };
  await assert.rejects(sendEmail({ subject: 'Unknown outcome' }), /Delivery status/);
  assert.equal(calls, 1);
});

test('sending another confirmed copy requires an explicit confirmation', async () => {
  clearClientSession();
  globalThis.window = new EventTarget();
  const calls = [];
  let accepted = false;
  window.confirm = () => accepted;
  globalThis.fetch = async (url, options) => {
    const payload = JSON.parse(options.body);
    calls.push(payload);
    return payload.resend_of === 'original'
      ? Response.json({ status: 'sent' })
      : Response.json({ detail: { code: 'already_sent', status: 'confirmed', operation_id: 'original', message: 'Already sent.' } }, { status: 409 });
  };
  await assert.rejects(sendEmail({ subject: 'Duplicate copy' }), /Already sent/);
  assert.equal(calls.length, 1);
  accepted = true;
  await sendEmail({ subject: 'Duplicate copy' });
  assert.equal(calls.length, 3);
  assert.equal(calls[2].resend_of, 'original');
  assert.notEqual(calls[1].request_id, calls[2].request_id);
});
