import assert from 'node:assert/strict';
import childProcess from 'node:child_process';
import { EventEmitter } from 'node:events';
import { syncBuiltinESMExports } from 'node:module';
import { test } from 'node:test';
import { check, forward, probe, routes, startBridge } from '../stdio_bridge.mjs';

test('platform binds one matching loopback port per service without development aliases', () => {
  const pairs = routes('--platform');
  assert.equal(new Set(pairs.map(([port]) => port)).size, 24);
  assert.ok(pairs.every(([port, target]) => port === target));
  assert.ok(pairs.some(([port]) => port === 443));
  assert.ok(!pairs.some(([port]) => [54443, 18443, 16082, 18088].includes(port)));
});

test('only the current session can acknowledge a private readiness challenge', () => {
  const nonce = 'ab'.repeat(32);
  for (const result of ['ok', 'replaced', 'failed']) {
    let response, acknowledge, destroyed = false;
    const socket = Object.assign(new EventEmitter(), {
      setEncoding() {}, setTimeout() {}, pause() {},
      destroy() { destroyed = true; },
      end(line) { response = JSON.parse(line); },
    });
    const bridge = { session: { windowsPid: 42, ping(callback) { acknowledge = callback; } } };
    probe(socket, bridge, { distro: 'test' });
    socket.emit('data', nonce.slice(0, 20));
    socket.emit('data', nonce.slice(20) + '\n');
    assert.equal(response, undefined);
    if (result === 'replaced') bridge.session = {};
    acknowledge(result === 'failed' ? new Error() : null);
    if (result === 'ok') {
      assert.deepEqual(response, { nonce, distro: 'test', pid: 42, ports: routes('--platform').map(([p]) => p) });
    } else {
      assert.ok(destroyed);
      assert.equal(response, undefined);
    }
  }
});

test('signal exit settles once and stale readable events cannot start a handshake', async t => {
  const child = Object.assign(new EventEmitter(), {
    stdout: Object.assign(new EventEmitter(), { readableLength: 4 }),
    exitCode: null, signalCode: null,
  });
  t.after(() => {
    t.mock.restoreAll();
    syncBuiltinESMExports();
  });
  t.mock.method(childProcess, 'execFileSync', () => 'bridge.mjs');
  const spawn = t.mock.method(childProcess, 'spawn', () => child);
  syncBuiltinESMExports();
  const bridge = startBridge('backend');
  child.emit('exit', null, 'SIGTERM');
  child.emit('close', null, 'SIGTERM');
  child.stdout.emit('readable');
  assert.equal(await bridge.done, 1);
  assert.equal(spawn.mock.callCount(), 1);
});

test('rejects unknown services before interop', () => {
  for (const service of ['unknown', '__proto__', 'constructor']) {
    assert.throws(() => startBridge(service), /Unknown bridge service/);
  }
});

test('closes new sockets during session shutdown and synchronous CONNECT races', () => {
  for (const session of [{ closed: true }, { destroyed: true }, { request() { throw Error(); } }]) {
    let closed = false;
    forward({ destroy() { closed = true; } }, session);
    assert.ok(closed);
  }
});

test('health checks distinguish HTML frontends and unhealthy JSON', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response('<html>'));
  await assert.rejects(check('mobile'), /frontend.*proxy/);
  fetch.mock.mockImplementation(async () => Response.json({status: 'DOWN'}));
  await assert.rejects(check('backend'), /not UP/);
  fetch.mock.mockImplementation(async () => Response.json({status: 'UP'}));
  await check('admin');
});
