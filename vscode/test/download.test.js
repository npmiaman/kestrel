// Download PDF: a Save dialog that starts in Downloads with the document's own name, and a copy (the original stays put).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');

const said = [];
let answer = null, lastDialog = null;
const vscodeStub = {
  workspace: { getConfiguration: () => ({ get: () => undefined }), workspaceFolders: [] },
  window: {
    showSaveDialog: async o => { lastDialog = o; return answer; },
    showInformationMessage: async (m) => { said.push(['info', m]); return undefined; },
    showWarningMessage: async (m) => { said.push(['warn', m]); },
    showErrorMessage: async (m) => { said.push(['error', m]); },
  },
  commands: { executeCommand() {} }, env: { openExternal() {} },
  Uri: { file: p => ({ fsPath: p }) }, ConfigurationTarget: {},
};
const load = Module._load;
Module._load = function (req, ...a) { return req === 'vscode' ? vscodeStub : load.call(this, req, ...a); };
const { Hub } = require('../extension.js');
Module._load = load;
const download = d => Hub.prototype.downloadPdf.call({}, d);

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-dl-'));
const pdf = path.join(dir, 'Invoice_INV-2026-001_Chitra_2026-12-02.pdf');
fs.writeFileSync(pdf, '%PDF-1.4 test');
const doc = { pdf, file_name: path.basename(pdf) };

test('the dialog starts in Downloads with the document\'s own name, and the PDF is copied there', async () => {
  const dest = path.join(dir, 'out', 'copy.pdf');
  fs.mkdirSync(path.dirname(dest));
  answer = { fsPath: dest };
  await download(doc);
  assert.equal(path.basename(lastDialog.defaultUri.fsPath), 'Invoice_INV-2026-001_Chitra_2026-12-02.pdf');
  assert.ok(lastDialog.defaultUri.fsPath.includes(path.join(os.homedir(), 'Downloads')) || lastDialog.defaultUri.fsPath.startsWith(os.homedir()));
  assert.deepEqual(lastDialog.filters, { PDF: ['pdf'] });
  assert.equal(fs.readFileSync(dest, 'utf8'), '%PDF-1.4 test');
  assert.ok(fs.existsSync(pdf)); // the original stays where Kestrel keeps it
  assert.deepEqual(said.pop(), ['info', 'Downloaded copy.pdf.']);
});

test('a name typed without .pdf still saves as a PDF; Cancel does nothing', async () => {
  answer = { fsPath: path.join(dir, 'for-chitra') };
  await download(doc);
  assert.ok(fs.existsSync(path.join(dir, 'for-chitra.pdf')));
  said.length = 0; answer = undefined;
  await download(doc);
  assert.deepEqual(said, []);
});

test('a PDF that is gone says so instead of failing quietly', async () => {
  await download({ pdf: path.join(dir, 'gone.pdf'), file_name: 'gone.pdf' });
  assert.match(said.pop()[1], /isn't on this computer any more/);
});

test('delete asks first; only "Delete" removes it, then the open preview closes and the lists refresh', async () => {
  const calls = [], refreshed = [];
  let closed = false;
  const fake = {
    fleet: {
      getJson: async () => ({ id: 7, kind: 'invoice', number: '36916', client: 'Chitra', file_name: 'Invoice_36916_Chitra_2026-12-02.pdf', pdf: '/x/a.pdf' }),
      request: async (m, p) => { calls.push(`${m} ${p}`); return {}; },
    },
    docs: new Map([['/x/a.pdf', { dispose: () => { closed = true; } }]]),
    bindings: new Set([{ onMessage: m => refreshed.push(m.type) }]),
  };
  vscodeStub.window.setStatusBarMessage = () => {};
  vscodeStub.window.showWarningMessage = async (msg, opts, ...buttons) => { said.push(['ask', msg, opts && opts.modal, buttons]); return undefined; };
  assert.equal(await Hub.prototype.deleteDocument.call(fake, 7), false);
  assert.deepEqual(said.pop(), ['ask', 'Delete invoice 36916 for Chitra?', true, ['Move to trash', 'Delete for good']]);
  assert.deepEqual(calls, []); // cancelled: nothing deleted
  vscodeStub.window.showWarningMessage = async () => 'Move to trash';
  assert.equal(await Hub.prototype.deleteDocument.call(fake, 7), true);
  assert.deepEqual(calls, ['DELETE /v1/documents/7']); // keeps a copy in the trash
  fake.docs.set('/x/a.pdf', { dispose() {} });
  vscodeStub.window.showWarningMessage = async () => 'Delete for good';
  await Hub.prototype.deleteDocument.call(fake, 7);
  assert.equal(calls.pop(), 'DELETE /v1/documents/7?forever=1');
  assert.ok(closed);
  assert.deepEqual(refreshed.slice(0, 2), ['documents', 'dashboard']);
});

test('the trash: restore goes straight back; delete for good and empty trash ask first', async () => {
  const calls = [];
  const fake = { fleet: { request: async (m, p) => { calls.push(`${m} ${p}`); return { number: '36916', client: 'Chitra' }; } }, bindings: new Set() };
  vscodeStub.window.setStatusBarMessage = () => {};
  await Hub.prototype.trashAction.call(fake, 'restore', 3);
  vscodeStub.window.showWarningMessage = async () => undefined;
  await Hub.prototype.trashAction.call(fake, 'erase', 3);
  await Hub.prototype.trashAction.call(fake, 'empty', 0);
  assert.deepEqual(calls, ['POST /v1/documents/3/restore']); // cancelled twice: nothing erased
  vscodeStub.window.showWarningMessage = async (m, o, button) => button;
  await Hub.prototype.trashAction.call(fake, 'erase', 3);
  await Hub.prototype.trashAction.call(fake, 'empty', 0);
  assert.deepEqual(calls.slice(1), ['DELETE /v1/documents/3/file', 'DELETE /v1/documents/trash']);
});
