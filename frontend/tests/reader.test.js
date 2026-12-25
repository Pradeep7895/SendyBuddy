import assert from 'node:assert/strict';
import test from 'node:test';
import { renderToStaticMarkup } from 'react-dom/server';
import { renderMail } from '../src/mailReader.js';
import { authorizeGoogle, calendarLink, fileRisk, otherRecipients, secureUrl, sensitive } from '../src/security.js';

test('preserves basic formatting without creating network or executable elements', () => {
  const markup = renderToStaticMarkup(renderMail(
    '<p style="color:blue"><strong>Report</strong></p><img src="https://images.example.org/pixel">' +
    '<form>untrusted</form><iframe></iframe><svg></svg><style>hidden</style><script>hidden</script>'));
  assert.match(markup, /<strong>Report<\/strong>/);
  assert.match(markup, /Image blocked/);
  assert.doesNotMatch(markup, /<img|src=|style=|iframe|untrusted|hidden|<svg|<form|<script/);
});

test('external navigation requires confirmation and isolates the new tab', t => {
  const open = t.mock.fn();
  const confirm = t.mock.fn(() => false);
  globalThis.window = { confirm, open };
  t.after(() => { delete globalThis.window; });
  const [link] = renderMail('<a href="https://billing.example.org/view">invoice</a>');
  const button = link.props.children.at(-1);
  button.props.onClick();
  assert.match(confirm.mock.calls[0].arguments[0], /billing\.example\.org/);
  assert.equal(open.mock.callCount(), 0);
  confirm.mock.mockImplementation(() => true);
  button.props.onClick();
  assert.deepEqual(open.mock.calls[0].arguments, ['https://billing.example.org/view', '_blank', 'noopener,noreferrer']);
});

test('rejects credentials, relative destinations, unsafe schemes and spoofed providers', () => {
  for (const input of ['http://example.org', 'file:///tmp', '/local', 'https://a@b.example', 'data:text/plain,hi']) {
    assert.equal(secureUrl(input), null);
  }
  assert.equal(calendarLink('https://calendar.google.com.example.org/calendar/event'), null);
  assert.ok(calendarLink('https://calendar.google.com/calendar/event?eid=1'));
  assert.throws(() => authorizeGoogle('https://login.example.org/o/oauth2/auth'), /Unexpected/);
});

test('review warnings identify recipients and risky names without sending data', () => {
  assert.deepEqual(otherRecipients(['ME@example.org; guest@example.org', 'guest@example.org'], 'me@example.org'),
    ['guest@example.org']);
  assert.ok(sensitive('Confidential report'));
  assert.ok(fileRisk('invoice.pdf.EXE'));
  assert.ok(fileRisk('report\u202eexe.pdf'));
  assert.equal(fileRisk('photo.jpg'), false);
});

test('message warnings cover standalone terms without matching longer unrelated words', () => {
  const terms = [
    'password', 'passcode', 'OTP', 'one-time code', 'API key', 'api_key',
    'private key', 'secret', 'confidential', 'access-token', '0'.repeat(16),
  ];
  for (const term of terms) assert.equal(sensitive(term), true);
  assert.equal(sensitive('The secretary reviewed the keyboard layout.'), false);
  assert.equal(sensitive('oneXtime code'), false);
  assert.equal(secureUrl('https://:example@example.org'), null);
});
