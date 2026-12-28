import test from 'node:test';
import assert from 'node:assert/strict';
import { consentToExternalAI } from '../src/aiPrivacy.js';

test('disabled inference makes no consent prompt', () => {
  assert.equal(consentToExternalAI({}, 'analysis', () => { throw Error('unexpected'); }), false);
});
test('consent identifies destination and fields and defaults to local on cancel', () => {
  let text;
  const status = { external_ai_origin: 'https://model.example.invalid' };
  assert.equal(consentToExternalAI(status, 'analysis', value => { text = value; return false; }), false);
  assert.match(text, /3,000 body characters/);
  assert.match(text, /https:\/\/model.example.invalid/);
  assert.equal(consentToExternalAI(status, 'compose', value => { text = value; return true; }), true);
  assert.match(text, /recipient, context notes/);
});
