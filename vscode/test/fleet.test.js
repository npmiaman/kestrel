// The extension host's own view of the Kestrel app: runs extension.js against a stubbed `vscode` and a fake local Kestrel API.
const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const Module = require('node:module');

const vscodeStub = {
  workspace: { getConfiguration: () => ({ get: k => (k === 'command' ? (global.__kestrelCmd || process.execPath) : k === 'autoStartApp' ? !!global.__autoStart : undefined) }), workspaceFolders: [] },
  window: {}, commands: {}, Uri: {}, ConfigurationTarget: {},
};
const load = Module._load;
Module._load = function (req, ...a) { return req === 'vscode' ? vscodeStub : load.call(this, req, ...a); };
const { Fleet } = require('../extension.js');
Module._load = load;

function fakeApp(profiles, status = 200) {
  const seen = [];
  const srv = http.createServer((req, res) => {
    seen.push({ url: req.url, key: req.headers['x-api-key'] });
    res.writeHead(status, { 'content-type': 'application/json' }); res.end(JSON.stringify(profiles));
  });
  return new Promise(ok => srv.listen(0, '127.0.0.1', () => ok({ srv, seen, port: srv.address().port })));
}
function fleetAgainst(port) {
  process.env.KESTREL_APP_PORT = String(port);
  const sent = [];
  const f = new Fleet({ broadcastFleet: () => sent.push({ ...f.state }) });
  f.key = 'k-test'; // skip `kestrel apikey`
  return { f, sent };
}

test('reports the app up, how many browsers run, and which run without a proxy', async () => {
  const { srv, seen, port } = await fakeApp([
    { id: 1, running: true, proxy_host: 'gw:80' }, { id: 2, running: true, proxy_host: '' }, { id: 3, running: false }]);
  try {
    const { f, sent } = fleetAgainst(port);
    await f.poll();
    assert.deepEqual(f.state, { up: true, signin: false, running: 2, noProxy: 1 });
    assert.equal(sent.length, 1);
    assert.deepEqual(seen[0], { url: '/v1/profiles', key: 'k-test' });
    await f.poll();
    assert.equal(sent.length, 1, 'no broadcast when nothing changed');
  } finally { srv.close(); }
});

test('says the app is off when nothing answers, and recovers', async () => {
  const dead = http.createServer(); await new Promise(r => dead.listen(0, '127.0.0.1', r));
  const port = dead.address().port; await new Promise(r => dead.close(r));
  const { f } = fleetAgainst(port);
  f.state = { up: true, signin: false, running: 1, noProxy: 0 };
  await f.poll();
  assert.deepEqual(f.state, { up: false, signin: false, running: 0, noProxy: 0 });
});

test('a rejected key is forgotten so the next poll fetches a fresh one', async () => {
  const { srv, port } = await fakeApp({ detail: 'bad key' }, 401);
  try {
    const { f } = fleetAgainst(port);
    await f.poll();
    assert.equal(f.state.up, false);
    assert.equal(f.key, null);
  } finally { srv.close(); }
});

test('Stop All Agents detaches the agent of every running profile, and only those', async () => {
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-stop-'));
  const log = path.join(dir, 'calls.log'), script = path.join(dir, 'kestrel');
  fs.writeFileSync(script, `#!/bin/sh\necho "$@" >> "${log}"\n`, { mode: 0o755 });
  global.__kestrelCmd = script;
  const { srv, port } = await fakeApp([{ id: 1, running: true, proxy_host: 'a:1' }, { id: 2, running: false }, { id: 3, running: true }]);
  try {
    const { f } = fleetAgainst(port);
    assert.equal(await f.stopAgents(), 2);
    const calls = fs.readFileSync(log, 'utf8').trim().split('\n').sort();
    assert.deepEqual(calls, ['agent detach 1', 'agent detach 3']);
  } finally { srv.close(); delete global.__kestrelCmd; }
});

test('an app with nobody signed in is up and asks for sign-in, and keeps its key', async () => {
  const { srv, port } = await fakeApp({ detail: 'not signed in' }, 401);
  try {
    const { f } = fleetAgainst(port);
    await f.poll();
    assert.deepEqual(f.state, { up: true, signin: true, running: 0, noProxy: 0 });
    assert.equal(f.key, 'k-test');
  } finally { srv.close(); }
});

test('when nothing answers past the grace period it starts the app once, then waits before trying again', async () => {
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-start-'));
  const log = path.join(dir, 'calls.log'), script = path.join(dir, 'kestrel');
  fs.writeFileSync(script, `#!/bin/sh\necho "$@" >> "${log}"\n`, { mode: 0o755 });
  global.__kestrelCmd = script; global.__autoStart = true;
  const dead = http.createServer(); await new Promise(r => dead.listen(0, '127.0.0.1', r));
  const port = dead.address().port; await new Promise(r => dead.close(r));
  try {
    const { f } = fleetAgainst(port);
    await f.poll();
    assert.equal(f.lastStart, 0, 'first refusal: give launchd/systemd its chance to restart it');
    f.downSince = Date.now() - 13000;                       // still down after the grace period
    await f.poll(); await f.poll();
    f.stop();
    for (let i = 0; i < 50 && !fs.existsSync(log); i++) await new Promise(r => setTimeout(r, 100)); // the app is spawned detached
    assert.deepEqual(fs.readFileSync(log, 'utf8').trim().split('\n'), [`app --no-window --port ${port}`]);
  } finally { delete global.__kestrelCmd; delete global.__autoStart; }
});

test('auto-start can be turned off', async () => {
  const dead = http.createServer(); await new Promise(r => dead.listen(0, '127.0.0.1', r));
  const port = dead.address().port; await new Promise(r => dead.close(r));
  const { f } = fleetAgainst(port);
  f.downSince = Date.now() - 60000;
  await f.poll();
  assert.equal(f.lastStart, 0);
  f.stop();
});
