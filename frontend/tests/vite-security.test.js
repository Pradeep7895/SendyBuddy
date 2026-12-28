import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, unlink, rmdir } from 'node:fs/promises';
import { request } from 'node:http';
import { join, dirname } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const root = fileURLToPath(new URL('../', import.meta.url));

function get(address, path, headers = {}) {
  return new Promise((resolve, reject) => {
    const req = request({ hostname: address.address, port: address.port, path, headers }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => { body += chunk; });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body }));
    });
    req.on('error', reject);
    req.end();
  });
}

function fsUrl(path) {
  return '/@fs/' + encodeURI(path.replaceAll('\\', '/').replace(/^\//, '')).replaceAll('#', '%23').replaceAll('?', '%3F');
}

test('patched development server binds locally and protects files while serving React', async (t) => {
  const inside = await mkdtemp(join(root, '.vite-canary-'));
  // Keep a real sibling of the allowed frontend root. Some Windows sandbox
  // temporary directories have virtual paths containing URL fragment markers.
  const outside = await mkdtemp(join(dirname(root.replace(/[\\/]$/, '')), '.vite-canary-outside-'));
  const allowed = join(inside, 'allowed.txt');
  const token = join(inside, 'token.pickle');
  const credentials = join(inside, 'credentials.json');
  const external = join(outside, 'outside.txt');
  const files = [allowed, token, credentials, external];
  t.after(async () => {
    for (const file of files) await unlink(file);
    await rmdir(inside);
    await rmdir(outside);
  });
  for (const file of files) await writeFile(file, 'SYNTHETIC-CANARY', 'utf8');

  const server = await createServer({
    root,
    configFile: join(root, 'vite.config.js'),
    logLevel: 'silent',
    server: { port: 0 },
  });
  t.after(() => server.close());
  await server.listen(0);
  const address = server.httpServer.address();
  assert.ok(['127.0.0.1', '::1'].includes(address.address), `Unexpected listener: ${address.address}`);
  assert.equal(server.config.server.strictPort, true);
  assert.equal(server.config.preview.host, 'localhost');
  assert.equal(server.config.server.proxy['/api'].target, 'http://127.0.0.1:8000');
  assert.equal(server.config.server.proxy['/auth'].target, 'http://127.0.0.1:8000');

  const page = await get(address, '/');
  assert.equal(page.status, 200);
  const policy = page.headers['content-security-policy'];
  assert.match(policy, /frame-ancestors 'none'/);
  assert.match(policy, /frame-src 'none'/);
  assert.doesNotMatch(policy, /script-src[^;]*'unsafe-inline'/);
  assert.equal(page.headers['referrer-policy'], 'no-referrer');
  assert.equal(page.headers['x-frame-options'], 'DENY');
  assert.equal(page.headers['x-content-type-options'], 'nosniff');
  for (const [, inline] of page.body.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)) {
    if (inline.trim()) {
      const hash = createHash('sha256').update(inline.replaceAll('\r\n', '\n')).digest('base64');
      assert.ok(policy.includes(hash), 'React refresh preamble must match CSP');
    }
  }
  assert.equal((await get(address, '/src/main.jsx')).status, 200);
  assert.equal((await get(address, '/@react-refresh')).status, 200);
  assert.equal((await get(address, fsUrl(allowed))).body, 'SYNTHETIC-CANARY');
  for (const file of [external, token, credentials]) {
    const result = await get(address, fsUrl(file));
    assert.equal(result.status, 403, `Protected test file was not rejected: ${file}`);
    assert.ok(!result.body.includes('SYNTHETIC-CANARY'));
  }

  assert.equal((await get(address, '/', { Host: 'attacker.invalid' })).status, 403);
  const crossOrigin = await get(address, '/src/main.jsx', { Origin: 'https://attacker.invalid' });
  assert.equal(crossOrigin.headers['access-control-allow-origin'], undefined);
});
