// The chat's client: which of the agency's clients a chat works for. One client locks `kestrel mcp` to its sessions (--client),
// "All clients" leaves Claude free to go across them; the extension host keeps the list the picker shows.
const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const Module = require('node:module');
const lib = require('../lib.js');

const vscodeStub = {
  workspace: { getConfiguration: () => ({ get: k => (k === 'command' ? process.execPath : k === 'autoStartApp' ? false : undefined) }), workspaceFolders: [] },
  window: {}, commands: {}, Uri: {}, ConfigurationTarget: {},
};
const load = Module._load;
Module._load = function (req, ...a) { return req === 'vscode' ? vscodeStub : load.call(this, req, ...a); };
const { Fleet } = require('../extension.js');
Module._load = load;

test('a chat for one client starts the server locked to it, and says so to Claude', () => {
  const get = () => undefined;
  assert.deepEqual(lib.buildMcpArgs('sends', get, { id: 3, name: 'Acme' }).args, ['mcp', '--client', '3']);
  assert.deepEqual(lib.buildMcpArgs('drafts', get, null).args, ['mcp', '--no-send']);
  const one = lib.clientPrompt({ id: 3, name: 'Acme' });
  assert.match(one, /works for Acme only/); assert.match(one, /refuses any other/);
  const all = lib.clientPrompt(null);
  assert.match(all, /Call clients\(\) first/); assert.match(all, /work_across_all_clients/); assert.match(all, /Never use one client's account/);
});

test('the extension host keeps the client list and tells the panels when it changes', async () => {
  let clients = [{ id: 1, name: 'Acme', notes: 'x', setup_version: 0 }];
  const srv = http.createServer((req, res) => {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify(req.url === '/v1/clients' ? clients : []));
  });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  try {
    process.env.KESTREL_APP_PORT = String(srv.address().port);
    let told = 0;
    const f = new Fleet({ broadcastFleet() {}, broadcastClients() { told++; } });
    f.key = 'k';
    await f.poll();
    assert.deepEqual(f.clients, [{ id: 1, name: 'Acme' }]); assert.equal(told, 1);
    await f.poll();
    assert.equal(told, 1, 'nothing changed, nothing sent');
    clients = [...clients, { id: 2, name: 'Beta' }];
    await f.poll();
    assert.deepEqual(f.clients.map(c => c.name), ['Acme', 'Beta']); assert.equal(told, 2);
    f.stop();
  } finally { srv.close(); }
});
