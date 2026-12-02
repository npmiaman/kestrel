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
    assert.deepEqual(f.clients, [{ id: 1, name: 'Acme', sheet_url: '' }]); assert.equal(told, 1);
    await f.poll();
    assert.equal(told, 1, 'nothing changed, nothing sent');
    clients = [...clients, { id: 2, name: 'Beta' }];
    await f.poll();
    assert.deepEqual(f.clients.map(c => c.name), ['Acme', 'Beta']); assert.equal(told, 2);
    f.stop();
  } finally { srv.close(); }
});

test('a panel can add a client: it is made in the app, and refusals come back as sentences', async () => {
  let clients = [], status = 200;
  const srv = http.createServer((req, res) => {
    let b = ''; req.on('data', d => { b += d; });
    req.on('end', () => {
      if (req.method === 'POST' && req.url === '/v1/clients') {
        if (status !== 200) { res.writeHead(status, { 'content-type': 'application/json' }); return res.end(JSON.stringify({ detail: 'needs role owner/admin' })); }
        const c = { id: clients.length + 1, name: JSON.parse(b).name };
        clients.push(c); res.writeHead(200, { 'content-type': 'application/json' }); return res.end(JSON.stringify(c));
      }
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify(req.url === '/v1/clients' ? clients : []));
    });
  });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  try {
    process.env.KESTREL_APP_PORT = String(srv.address().port);
    let told = 0;
    const f = new Fleet({ broadcastFleet() {}, broadcastClients() { told++; } });
    f.key = 'k';
    assert.deepEqual(await f.createClient('Acme'), { id: 1, name: 'Acme' });
    assert.deepEqual(f.clients, [{ id: 1, name: 'Acme', sheet_url: '' }]); assert.ok(told >= 1, 'every panel hears about it');
    status = 403;
    await assert.rejects(f.createClient('Beta'), /Only owners and admins can add clients/);
    status = 409;
    await assert.rejects(f.createClient('Acme'), /already a client called "Acme"/);
    f.stop();
  } finally { srv.close(); }
});

test("Claude's brief carries the live picture: who is working on what, and the last 2 hours", () => {
  const now = 10000;
  const act = { working: [{ profile: 'acme-1', client: 'Acme', client_id: 1, doing: 'Messaging u/bob' }, { profile: 'beta-1', client: 'Beta', client_id: 2, doing: 'Browsing r/x' }],
    events: [{ kind: 'dm', target: 'alice', status: 'done', profile: 'acme-2', client: 'Acme', client_id: 1, subreddit: 'saas', updated: now - 600 },
             { kind: 'comment', target: '/r/x/comments/1/t', title: 'Old', status: 'done', profile: 'acme-1', client_id: 1, updated: now - 9000 }] };
  const all = lib.liveSnapshot(act, null, now);
  assert.match(all, /acme-1 \(Acme\): Messaging u\/bob/); assert.match(all, /beta-1 \(Beta\): Browsing r\/x/);
  assert.match(all, /acme-2 \(Acme\) DMed u\/alice in r\/saas, 10 min ago/); assert.doesNotMatch(all, /Old/);
  assert.doesNotMatch(lib.liveSnapshot(act, { id: 1, name: 'Acme' }, now), /beta-1/, 'a chat for one client sees that client');
  assert.match(lib.liveSnapshot(null, null), /not available/);
});

test("Claude's brief says how much of the to-do list is due", () => {
  assert.equal(lib.todoLine([]), 'To-do list: empty.');
  const s = lib.todoLine([{ title: 'Update trackers', state: 'due' }, { title: 'Book calls', state: 'needs_how' }, { title: 'X', state: 'done' }]);
  assert.match(s, /1 due today \(Update trackers\), 1 waiting for a how-to/); assert.match(s, /todo_done/);
});

test('the to-do list runs once a day when VS Code is on, and only when something is due', () => {
  const { Hub } = require('../extension.js');
  const state = new Map(), sent = [], opened = [];
  const fake = {
    context: { globalState: { get: k => state.get(k), update: (k, v) => state.set(k, v) } },
    fleet: { todos: [{ title: 'Book calls', state: 'needs_how' }] },
    newChat() { return { send: t => sent.push(t) }; },
    openPanel(chat, opts) { opened.push(opts); },
  };
  const run = d => Hub.prototype.maybeAutoRunTodos.call(fake, d);
  const mon = new Date(2026, 10, 30, 9), monLater = new Date(2026, 10, 30, 17), tue = new Date(2026, 11, 1, 9);
  assert.equal(run(mon), false, 'nothing due (everything waits for a how-to): no run');
  fake.fleet.todos.push({ title: 'Update trackers', state: 'due' });
  assert.equal(run(mon), true);
  assert.equal(sent.length, 1); assert.match(sent[0], /Go through today's to-do list \(1 due\)/);
  assert.deepEqual(opened, [{ focus: false }], 'opens beside, without taking focus');
  assert.equal(run(monLater), false, 'a reload later the same day does not run it again');
  assert.equal(run(tue), true, 'the next day it runs again');
});

test("a client's tracker sheet opens as Google's read-only preview, and only real Sheets links do", () => {
  const s = lib.sheetPreview(' https://docs.google.com/spreadsheets/d/1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc/edit?usp=drivesdk ');
  assert.equal(s.preview, 'https://docs.google.com/spreadsheets/d/1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc/edit?rm=minimal'); // live, not the cached /preview
  assert.equal(s.edit, 'https://docs.google.com/spreadsheets/d/1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc/edit');
  for (const bad of ['', null, 'https://evil.example/spreadsheets/d/1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc',
    'http://docs.google.com/spreadsheets/d/1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc', 'https://docs.google.com/document/d/1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc'])
    assert.equal(lib.sheetPreview(bad), null, String(bad));
});

test("tracker_open's result says which sheet to open; anything else opens nothing", () => {
  const url = 'https://docs.google.com/spreadsheets/d/1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc/edit';
  assert.deepEqual(lib.trackerToOpen([{ t: 'text', v: JSON.stringify({ client: 'Ishit', sheet_url: url, note: 'x' }) }]), { client: 'Ishit', sheet_url: url });
  for (const bad of [[], null, [{ t: 'text', v: 'not json' }], [{ t: 'text', v: JSON.stringify({ client: 'Ishit', sheet_url: 'https://evil.example/x' }) }]])
    assert.equal(lib.trackerToOpen(bad), null);
});

test('full access swaps the Kestrel-only scope for "do whatever is asked", and keeps the Kestrel rules', () => {
  const full = lib.scopePrompt(true), strict = lib.scopePrompt(false);
  assert.equal(strict, lib.SCOPE_PROMPT);
  assert.ok(!full.includes('Scope, strictly') && !full.includes('no access to the user') && full.includes('NOT limited to Kestrel'));
  assert.ok(full.includes('FORMAT IS LOCKED') && full.includes('DATA freely') && full.includes('How to work:') && full.includes('shared_limits'));
});

test('messages sent while Claude works queue up and go out one by one; stopping pauses the rest', () => {
  const q = new lib.MessageQueue();
  const a = q.add({ text: 'first' }), b = q.add({ text: 'second', attachments: [{ kind: 'file', label: 'x.png' }], web: true });
  assert.deepEqual(q.view(), { type: 'queue', paused: false, items: [{ id: a.id, text: 'first', files: 0, web: false }, { id: b.id, text: 'second', files: 1, web: true }] });
  assert.notEqual(a.id, b.id);
  q.pause();
  assert.equal(q.take(), null); // stopped: nothing goes until Resume
  q.resume();
  assert.equal(q.take().text, 'first');
  assert.ok(q.remove(b.id) && !q.remove(b.id));
  assert.equal(q.take(), null);
  q.pause(); assert.equal(q.paused, false); // an empty queue is never "paused"
  const left = new lib.MessageQueue([{ id: 'q1', text: 'from before the restart', attachments: [] }], true);
  assert.equal(left.take(), null);
});

test('a made or opened document comes back with its PDF and page images; anything else opens nothing', () => {
  const doc = { number: 'PGN-2026-001', pdf: '/x/Invoice_PGN-2026-001_Ishit_2026-12-02.pdf', preview: ['/x/p1.png'] };
  assert.deepEqual(lib.docToOpen([{ t: 'text', v: JSON.stringify(doc) }]), doc);
  for (const bad of [[], null, [{ t: 'text', v: 'nope' }], [{ t: 'text', v: JSON.stringify({ pdf: '/x/a.docx', preview: [] }) }], [{ t: 'text', v: JSON.stringify({ pdf: '/x/a.pdf' }) }]])
    assert.equal(lib.docToOpen(bad), null);
});

test("a document's preview tab shows its pages as images, says what's missing, and loads nothing from outside", () => {
  const Module = require('node:module'), fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const load = Module._load;
  Module._load = function (req, ...a) { return req === 'vscode' ? { workspace: { getConfiguration: () => ({ get: () => undefined }), workspaceFolders: [] }, window: {}, commands: {}, Uri: {}, ConfigurationTarget: {} } : load.call(this, req, ...a); };
  const { documentHtml } = require('../extension.js');
  Module._load = load;
  const page = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-doc-')), 'p1.png');
  fs.writeFileSync(page, Buffer.from([0x89, 0x50, 0x4e, 0x47]));
  const h = documentHtml({ file_name: 'Invoice_PGN-2026-001_Acme_2026-12-02.pdf', kind: 'invoice', status: 'draft', missing: ['our GSTIN'] }, [page], 'abc');
  assert.match(h, /<img src="data:image\/png;base64,iVBORw=="/);
  assert.match(h, /Missing: our GSTIN/);
  assert.match(h, /img-src data:;/);
  assert.match(h, /Invoice_PGN-2026-001_Acme_2026-12-02\.pdf/);
  for (const id of ['in', 'out', 'pct', 'save', 'pdf', 'reveal']) assert.match(h, new RegExp(`id="${id}"`)); // zoom, Download PDF, Open PDF, Show in Finder
  assert.match(documentHtml({ file_name: 'x.pdf', missing: [] }, [], 'n'), /No preview: the PDF is missing/);
});

test('Kestrel speaks to the person and for their business, never about "the agency"', () => {
  const v = lib.voicePrompt({ name: 'Aman', team: 'Pigeon', business: 'Pigeon' });
  assert.match(v, /talking to: Aman, who runs Pigeon/);
  assert.match(v, /"you"/);
  assert.match(v, /Pigeon's agreement/);
  assert.match(v, /Never call it "the agency"/);
  assert.match(lib.voicePrompt(null), /the person who runs this business/);
  assert.ok(!/the agency's/.test(lib.SCOPE_PROMPT) && !/the agency's/.test(lib.clientPrompt(null)));
});
