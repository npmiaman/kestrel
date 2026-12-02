// The message queue end to end, with a stand-in for the `claude` CLI: messages sent while a reply is running wait, then go out
// one at a time in order; Stop pauses the rest until Resume; a removed message never goes.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-queue-'));
const fake = path.join(dir, 'claude');
const runs = path.join(dir, 'runs.log');
// prints a session and a reply for the prompt it was given (the last argument), slowly enough to queue behind
fs.writeFileSync(fake, `#!/usr/bin/env node
const p = process.argv[process.argv.length - 1];
require('fs').appendFileSync(${JSON.stringify(runs)}, p.split('\\n')[0] + '\\n');
process.on('SIGINT', () => process.exit(130));
console.log(JSON.stringify({ type: 'system', subtype: 'init', session_id: 's1', model: 'm', mcp_servers: [], tools: [] }));
setTimeout(() => { console.log(JSON.stringify({ type: 'assistant', session_id: 's1', message: { content: [{ type: 'text', text: 'ok: ' + p }] } })); process.exit(0); }, 250);
`, { mode: 0o755 });

const settings = { claudePath: fake, extraArgs: [], permissionMode: 'acceptEdits', fullAccess: true, command: process.execPath, autoStartApp: false };
const vscodeStub = {
  workspace: { getConfiguration: () => ({ get: k => settings[k] }), workspaceFolders: [] },
  window: {}, commands: {}, Uri: {}, ConfigurationTarget: {},
};
const load = Module._load;
Module._load = function (req, ...a) { return req === 'vscode' ? vscodeStub : load.call(this, req, ...a); };
const { Chat } = require('../extension.js');
Module._load = load;

function newChat() {
  const hub = { store: { save() {} }, fleet: { activity: null, todos: [] }, titleChanged() {}, historyChanged() {}, guardCommand: () => 'true' };
  const chat = new Chat(hub, { id: 'c1', title: '', created: 0, updated: 0, cwd: dir, runDir: dir }, []);
  const seen = [];
  chat.views.add({ webview: { postMessage: m => seen.push(m) } });
  return { chat, seen };
}
const until = (f, ms = 5000) => new Promise((ok, bad) => { const t0 = Date.now(), t = setInterval(() => { if (f()) { clearInterval(t); ok(); } else if (Date.now() - t0 > ms) { clearInterval(t); bad(new Error('timed out')); } }, 20); });
const ran = () => (fs.existsSync(runs) ? fs.readFileSync(runs, 'utf8').trim().split('\n').filter(Boolean) : []);

test('three messages sent at once run one after another, in order', async () => {
  fs.rmSync(runs, { force: true });
  const { chat, seen } = newChat();
  chat.send('one'); chat.send('two'); chat.send('three');
  assert.equal(chat.running, true);
  assert.deepEqual(chat.queue.items.map(i => i.text), ['two', 'three']);
  assert.deepEqual(seen.filter(m => m.type === 'queue').pop().items.map(i => i.text), ['two', 'three']);
  await until(() => ran().length === 3 && !chat.running);
  assert.deepEqual(ran(), ['one', 'two', 'three']);
  assert.equal(chat.queue.items.length, 0);
  assert.deepEqual(chat.log.filter(m => m.type === 'user').map(m => m.text), ['one', 'two', 'three']);
});

test('Stop pauses what is queued; Resume sends it; a removed message never goes', async () => {
  fs.rmSync(runs, { force: true });
  const { chat } = newChat();
  chat.send('working'); chat.send('keep'); chat.send('drop');
  chat.queue.remove(chat.queue.items[1].id);
  await until(() => ran().length === 1); // stop it mid-reply
  chat.stop();
  await until(() => !chat.running);
  await new Promise(r => setTimeout(r, 300));
  assert.deepEqual(ran(), ['working']);
  assert.equal(chat.queue.paused, true);
  chat.queue.resume(); chat.runNext();
  await until(() => ran().length === 2 && !chat.running);
  assert.deepEqual(ran(), ['working', 'keep']);
});
