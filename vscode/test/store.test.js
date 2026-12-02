// Chat history: kept as files here and in the app's chats database; merged both ways, deletions respected, two windows never
// drop each other's chats. The "app" here is a stand-in with the same rules as kestrel/chats.py.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');

const vscodeStub = { workspace: { getConfiguration: () => ({ get: () => undefined }), workspaceFolders: [] }, window: {}, commands: {}, Uri: {}, ConfigurationTarget: {} };
const load = Module._load;
Module._load = function (req, ...a) { return req === 'vscode' ? vscodeStub : load.call(this, req, ...a); };
const { Store } = require('../extension.js');
Module._load = load;

function fakeApp() { // kestrel/chats.py's rules, in memory
  const chats = new Map(); let up = true;
  const app = {
    chats, down() { up = false; }, upAgain() { up = true; },
    async request(method, p, body) {
      if (!up) throw Object.assign(new Error('down'), { code: 'ECONNREFUSED' });
      const id = decodeURIComponent((p.match(/\/v1\/chats\/([^?]+)/) || [])[1] || '');
      if (method === 'GET' && p.startsWith('/v1/chats?')) return [...chats.entries()].map(([k, c]) => c.deleted ? { id: k, deleted: c.deleted } : { ...c.meta, id: k, events: c.log.length });
      if (method === 'GET') { const c = chats.get(id); if (!c || c.deleted) throw new Error('404'); return { meta: { ...c.meta, id }, log: c.log }; }
      if (method === 'DELETE') { chats.set(id, { deleted: Date.now(), meta: {}, log: [] }); return { id, deleted: 1 }; }
      if (method === 'PUT') {
        const c = chats.get(id) || { meta: {}, log: [] };
        if (c.deleted) return { id, deleted: c.deleted };
        if (body.start > c.log.length) return { id, events: c.log.length, need_from: c.log.length };
        c.log = c.log.slice(0, body.start).concat(body.events); c.meta = body.meta; chats.set(id, c);
        return { id, events: c.log.length };
      }
    },
  };
  return app;
}
const dir = () => fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-store-'));
const chat = (id, title, updated, log) => ({ id, meta: { id, title, created: 1, updated }, log });
const wait = ms => new Promise(r => setTimeout(r, ms));

test('a saved chat reaches the database, only new events after the first time', async () => {
  const app = fakeApp(), s = new Store(dir()); s.remote = app;
  const c = chat('a', 'first', 10, [{ type: 'user', text: 'hi' }]);
  s.save(c, true); await wait(20);
  assert.deepEqual(app.chats.get('a').log, [{ type: 'user', text: 'hi' }]);
  const sent = []; const req = app.request; app.request = async (m, p, b) => { if (m === 'PUT') sent.push(b.start); return req(m, p, b); };
  c.log.push({ type: 'text', text: 'hello' }); c.meta.updated = 11; s.save(c, true); await wait(20);
  assert.deepEqual(sent, [1]); // only the new event
  assert.equal(app.chats.get('a').log.length, 2);
});

test('history comes back from the database when the local files are gone', async () => {
  const app = fakeApp();
  const s1 = new Store(dir()); s1.remote = app;
  s1.save(chat('a', 'kept', 10, [{ type: 'user', text: 'remember me' }]), true); await wait(20);
  const s2 = new Store(dir()); s2.remote = app; // a fresh folder: as if VS Code's storage was wiped
  assert.equal(await s2.sync(), true);
  assert.deepEqual(s2.list().map(m => m.title), ['kept']);
  assert.deepEqual(s2.load('a'), [{ type: 'user', text: 'remember me' }]);
});

test('chats made while the app was down go up when it is back; deletions win everywhere', async () => {
  const app = fakeApp(); app.down();
  const s = new Store(dir()); s.remote = app;
  s.save(chat('off', 'made offline', 5, [{ type: 'user', text: 'x' }]), true); await wait(20);
  assert.equal(app.chats.size, 0);
  app.upAgain(); await s.sync();
  assert.equal(app.chats.get('off').log.length, 1);
  const other = new Store(dir()); other.remote = app; await other.sync();
  other.remove('off'); await wait(20);
  await s.sync();
  assert.deepEqual(s.list(), []); // deleted in the other window: gone here too, and stays gone
  s.save(chat('off', 'made offline', 9, [{ type: 'user', text: 'x' }]), true); await wait(20);
  assert.ok(app.chats.get('off').deleted);
});

test("two windows sharing one folder never drop each other's chats", () => {
  const d = dir();
  const w1 = new Store(d), w2 = new Store(d); // both loaded the (empty) history list
  w1.save(chat('one', 'from window 1', 1, []), true);
  w2.save(chat('two', 'from window 2', 2, []), true); // used to overwrite the list from memory and lose 'one'
  assert.deepEqual(new Store(d).list().map(m => m.id).sort(), ['one', 'two']);
  w1.remove('two');
  w2.save(chat('three', 'later', 3, []), true); // window 2 still remembers 'two': it must not come back
  assert.deepEqual(new Store(d).list().map(m => m.id).sort(), ['one', 'three']);
});
