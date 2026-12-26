// Windows-to-guest loopback transport. stdout belongs exclusively to HTTP/2.
import { execFileSync, spawn } from 'node:child_process';
import { Console } from 'node:console';
import { chmodSync, lstatSync, readFileSync, unlinkSync } from 'node:fs';
import { once } from 'node:events';
import { connect as http2Connect, performServerHandshake } from 'node:http2';
import { connect, createServer } from 'node:net';
import { resolve } from 'node:path';
import { Duplex } from 'node:stream';
import { fileURLToPath } from 'node:url';

const host = '127.0.0.1';
const config = JSON.parse(readFileSync(new URL('./wsl.config.json', import.meta.url), 'utf8'));
const { ports, platformPorts } = config;
const platform = '--platform';
if (!Array.isArray(platformPorts) || platformPorts.length !== 24 ||
    new Set(platformPorts).size !== platformPorts.length ||
    !platformPorts.every(n => Number.isInteger(n) && n > 0 && n <= 65535)) {
  throw new Error('Invalid platform ports');
}
if (config.version !== 1 || !ports || Array.isArray(ports) || typeof ports !== 'object') {
  throw new Error('Invalid WSL bridge configuration');
}
const listeners = new Set();
for (const [service, pair] of Object.entries(ports)) {
  if (!/^[a-z][a-z0-9-]*$/.test(service) || !Array.isArray(pair) || pair.length !== 2 ||
      !pair.every(n => Number.isInteger(n) && n > 0 && n <= 65535) || listeners.has(pair[0])) {
    throw new Error('Invalid or duplicate WSL bridge port');
  }
  listeners.add(pair[0]);
}

export function routes(service) {
  if (service === platform) return platformPorts.map(port => [port, port]);
  if (!Object.hasOwn(ports, service)) throw new Error('Unknown bridge service');
  return [[...ports[service]]];
}

function couple(left, right) {
  const close = () => { left.destroy(); right.destroy(); };
  for (const stream of [left, right]) {
    stream.once('error', close);
    stream.once('close', close);
  }
}

export function forward(socket, session, target) {
  if (!session || session.closed || session.destroyed) return socket.destroy();
  try {
    const stream = session.request({ ':method': 'CONNECT', ':authority': `localhost:${target}` },
                                   { endStream: false });
    couple(socket, stream);
    stream.once('response', headers => {
      if (headers[':status'] !== 200 || socket.destroyed) return stream.destroy();
      socket.pipe(stream).pipe(socket);
    });
  } catch {
    socket.destroy();
  }
}

export function serveGuest(pipe, service) {
  const allowed = new Map(routes(service).map(([, port]) => [`localhost:${port}`, port]));
  const session = performServerHandshake(pipe);
  session.on('stream', (stream, headers) => {
    stream.on('error', () => stream.destroy());
    if (service === platform && headers[':method'] === 'GET' && headers[':path'] === '/owner' &&
        !session.windowsPid && /^[1-9]\d{0,9}$/.test(headers['x-pid'])) {
      session.windowsPid = Number(headers['x-pid']);
      stream.respond({ ':status': 204 });
      stream.end();
      return;
    }
    const port = allowed.get(headers[':authority']);
    if (headers[':method'] !== 'CONNECT' || !port) {
      stream.respond({ ':status': 403 });
      stream.end();
      return;
    }
    const socket = connect(port, host);
    couple(socket, stream);
    socket.setTimeout(8000, () => socket.destroy());
    socket.once('connect', () => {
      socket.setTimeout(0);
      if (stream.closed || stream.destroyed) return socket.destroy();
      stream.respond({ ':status': 200 });
      stream.pipe(socket).pipe(stream);
    });
  });
  return session;
}

async function listenOnWindows(service) {
  let session;
  const servers = [];
  const stop = code => {
    for (const listener of servers) listener.close();
    session?.destroy();
    process.exit(code);
  };
  process.stdin.once('end', () => stop(1));
  for (const [port, target] of routes(service)) {
    const listener = createServer(socket => forward(socket, session, target));
    servers.push(listener);
    listener.once('error', error => {
      console.error(`Windows loopback port ${port} unavailable (${error.code})`);
      stop(2);
    });
    listener.listen(port, host);
    await once(listener, 'listening');
  }
  const pipe = Duplex.from({ readable: process.stdin, writable: process.stdout });
  session = http2Connect('http://localhost', { createConnection: () => pipe });
  session.once('error', () => stop(1));
  session.once('close', () => stop(1));
  if (service === platform) {
    const owner = session.request({ ':path': '/owner', 'x-pid': String(process.pid) });
    owner.on('error', () => stop(1));
    owner.resume();
    owner.end();
  }
  console.error(`${service}: ${servers.length} loopback listener(s)`);
}

export function startBridge(service, retries = 2, identity = []) {
  routes(service);
  if (!Number.isSafeInteger(retries) || retries < 0) throw new RangeError('Invalid retry count');
  const path = execFileSync('wslpath', ['-w', fileURLToPath(import.meta.url)],
                            { encoding: 'utf8', timeout: 5000 }).trim();
  let child, timer, session, stopped = false;
  let finish;
  const done = new Promise(resolve => { finish = resolve; });
  function launch() {
    const current = child = spawn('node.exe', [path, service, ...identity], { stdio: ['pipe', 'pipe', 'inherit'] });
    current.once('error', error => console.error(`${service}: node.exe ${error.code}`));
    current.stdout.once('readable', () => {
      if (stopped || child !== current || current.exitCode !== null || current.signalCode !== null ||
          !current.stdout.readableLength || !current.stdin.writable) return;
      const pipe = Duplex.from({ readable: current.stdout, writable: current.stdin });
      const active = session = serveGuest(pipe, service);
      active.on('error', () => active.destroy());
      active.once('close', () => current.stdin.end());
    });
    current.once('exit', () => session?.destroy());
    current.once('close', code => {
      session?.destroy();
      session = child = undefined;
      if (stopped) return finish(0);
      if (code === null || code < 0) return finish(1);
      if (code === 1 && retries-- > 0) {
        console.error(`${service}: transport closed, retrying in 2 seconds`);
        timer = setTimeout(launch, 2000);
        return;
      }
      if (code === 2) console.error(`${service}: cannot bind Windows listener`);
      finish(code || 1);
    });
  }
  launch();
  return {
    done,
    get session() { return session; },
    stop() {
      stopped = true;
      clearTimeout(timer);
      session?.destroy();
      if (child) child.kill();
      else finish(0);
      return done;
    },
  };
}

export async function check(service) {
  if (service === platform) throw new Error('Use platform diagnostics');
  const [[port]] = routes(service);
  if (service === 'https') throw new Error('Verify HTTPS with the configured TLS hostname');
  const url = `http://${host}:${port}${service === 'swagger' ? '/' : '/api/health'}`;
  const response = await fetch(url, { signal: AbortSignal.timeout(8000), redirect: 'error' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  if (service === 'swagger') {
    if (!/swagger ui/i.test(await response.text())) throw new Error('Expected Swagger UI');
  } else {
    const body = await response.json().catch(() => {
      throw new Error('Expected health JSON. Check the frontend /api/health proxy.');
    });
    if (body?.status !== 'UP') throw new Error('Backend not UP');
  }
  console.error(`${service} OK`);
}

export function probe(socket, bridge, identity) {
  socket.on('error', () => socket.destroy());
  socket.setTimeout(3000, () => socket.destroy());
  let input = '';
  socket.setEncoding('ascii');
  socket.on('data', data => {
    input += data;
    if (input.length > 129) return socket.destroy();
    if (!input.includes('\n')) return;
    socket.pause();
    const nonce = input.slice(0, -1);
    const session = bridge.session;
    if (!/^[a-f0-9]{16,128}$/.test(nonce) || !session?.windowsPid ||
        session.closed || session.destroyed) return socket.destroy();
    try {
      session.ping(error => {
        if (error || session !== bridge.session || session.closed || session.destroyed) return socket.destroy();
        socket.end(JSON.stringify({ ...identity, nonce, ports: platformPorts, pid: session.windowsPid }) + '\n');
      });
    } catch { socket.destroy(); }
  });
}

async function runPlatform([distro, revision, registration]) {
  if (!distro || distro !== process.env.WSL_DISTRO_NAME || !/^[a-f0-9]{40}$/.test(revision) ||
      !/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(registration)) {
    throw new Error('Invalid platform identity');
  }
  const directory = resolve('.tiny-swarm-world');
  const state = lstatSync(directory);
  if (!state.isDirectory() || state.uid !== process.getuid() || (state.mode & 0o022)) {
    throw new Error('Unsafe platform directory');
  }
  process.umask(0o077);
  const path = resolve(directory, 'stdio.sock');
  const previous = lstatSync(path, { throwIfNoEntry: false });
  if (previous) {
    if (!previous.isSocket() || previous.uid !== process.getuid()) throw new Error('Unexpected socket owner');
    const client = connect(path);
    try {
      await once(client, 'connect');
      throw new Error('Platform bridge already running');
    } catch (error) {
      if (error.code !== 'ECONNREFUSED' || lstatSync(path).ino !== previous.ino) throw error;
      unlinkSync(path);
    } finally { client.destroy(); }
  }
  let bridge;
  const server = createServer(socket => probe(socket, bridge, { distro, revision, registration }));
  server.listen(path);
  await once(server, 'listening');
  try {
    chmodSync(path, 0o600);
    bridge = startBridge(platform, 2, [distro, revision, registration]);
    process.once('SIGINT', bridge.stop);
    process.once('SIGTERM', bridge.stop);
    process.exitCode = await bridge.done;
  } finally { server.close(); }
}

async function main([service, ...names]) {
  if (service === '--check') {
    for (const name of names.length ? names : ['mobile', 'admin', 'backend']) {
      try { await check(name); }
      catch (error) { console.error(name, error.message); process.exitCode = 1; }
    }
  } else if (process.platform === 'win32') {
    globalThis.console = new Console(process.stderr, process.stderr);
    await listenOnWindows(service);
  } else if (service === platform) {
    await runPlatform(names);
  } else {
    const bridge = startBridge(service);
    process.once('SIGINT', bridge.stop);
    process.once('SIGTERM', bridge.stop);
    process.exitCode = await bridge.done;
  }
}

if (import.meta.main ?? (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1]))) {
  main(process.argv.slice(2)).catch(error => { console.error(error.message); process.exitCode = 1; });
}
