// The tracker format lock: Kestrel's chat may change a tracker's data, never its format.
const test = require('node:test');
const assert = require('node:assert/strict');
const cp = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const G = require('../guard.js');

const T = '1rhCDeyX0dL5rZB9jrzA0_CDgliX2HANem3nutCkyQIc'; // a client's tracker
const OTHER = '1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms'; // some other spreadsheet
const MULTI = 'mcp__claude_ai_Composio__COMPOSIO_MULTI_EXECUTE_TOOL';
const PROXY = 'mcp__claude_ai_Composio__COMPOSIO_PROXY_EXECUTE';
const BENCH = 'mcp__claude_ai_Composio__COMPOSIO_REMOTE_WORKBENCH';
const one = (slug, args) => G.check(MULTI, { tools: [{ tool_slug: slug, arguments: { spreadsheet_id: T, ...args } }] }, [T]);
const ok = x => assert.equal(x, null);
const no = x => assert.equal(x, G.REASON);

test('ranges are read the way Google reads them', () => {
  assert.deepEqual(G.parseRange("'Comments'!A2:M2"), { sheet: 'comments', c1: 0, c2: 12, r1: 2, r2: 2 });
  assert.deepEqual(G.parseRange('DMs'), { sheet: 'dms', c1: 0, c2: Infinity, r1: 1, r2: Infinity }); // a bare tab name, not column DMS
  assert.deepEqual(G.parseRange('Comments!J:J'), { sheet: 'comments', c1: 9, c2: 9, r1: 1, r2: Infinity });
  assert.equal(G.parseRange('C13').sheet, ''); // no tab: the first one, the Overview
});

test('data goes through: rows below the header, and the Overview\'s input cells', () => {
  ok(one('GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND', { range: 'Comments!A1', values: [['2 Dec']] }));
  ok(one('GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND', { range: 'DMs', values: [['x']] }));
  ok(one('GOOGLESHEETS_VALUES_UPDATE', { range: 'Comments!J5', values: [['Removed by mod']] }));
  ok(one('GOOGLESHEETS_UPDATE_VALUES_BATCH', { data: [{ range: 'Posts!K2:L9', values: [] }, { range: 'Overview!C40', values: [['2 Dec']] }] }));
  ok(one('GOOGLESHEETS_VALUES_UPDATE', { range: 'Overview!C13', values: [['This week: 40 comments']] }));
  ok(one('GOOGLESHEETS_VALUES_UPDATE', { range: 'Overview!C28:H30', values: [] })); // weekly targets
  ok(one('GOOGLESHEETS_SPREADSHEETS_VALUES_BATCH_CLEAR', { ranges: ['Issues!A2:J50'] }));
  ok(one('GOOGLESHEETS_DELETE_DIMENSION', { sheet_name: 'Comments', dimension: 'ROWS', start_index: 4, end_index: 6 }));
  ok(one('GOOGLESHEETS_DELETE_DIMENSION', { delete_dimension_request: { range: { sheet_id: 3, dimension: 'ROWS', start_index: 1, end_index: 2 } } }));
  ok(one('GOOGLESHEETS_BATCH_GET', { ranges: ['Overview!A1:J45'] }));
  ok(one('GOOGLESHEETS_GET_SPREADSHEET_INFO', {}));
  ok(one('GOOGLEDRIVE_COPY_FILE', { file_id: G.TEMPLATE_ID, name: 'Acme × Pigeon – Reddit tracker' })); // a new client's sheet
});

test('format changes are refused: columns, headers, tabs, formatting, the Overview\'s formulas and layout', () => {
  no(one('GOOGLESHEETS_DELETE_DIMENSION', { sheet_name: 'Comments', dimension: 'COLUMNS', start_index: 0, end_index: 1 }));
  no(one('GOOGLESHEETS_DELETE_DIMENSION', { sheet_name: 'Comments', dimension: 'ROWS', start_index: 0, end_index: 1 })); // the header
  no(one('GOOGLESHEETS_DELETE_DIMENSION', { sheet_id: 0, dimension: 'ROWS', start_index: 5, end_index: 6 })); // the Overview
  no(one('GOOGLESHEETS_VALUES_UPDATE', { range: 'Comments!A1:M1', values: [['Date']] })); // renaming a column
  no(one('GOOGLESHEETS_VALUES_UPDATE', { range: 'Comments!A:A', values: [] }));
  no(one('GOOGLESHEETS_VALUES_UPDATE', { range: 'Overview!B6', values: [['12']] })); // typing over a number tile's formula
  no(one('GOOGLESHEETS_VALUES_UPDATE', { range: 'C6', values: [['12']] })); // no tab given = the Overview
  no(one('GOOGLESHEETS_CLEAR_VALUES', { range: 'Overview!A1:J45' }));
  no(one('GOOGLESHEETS_ADD_SHEET', { title: 'Notes' }));
  no(one('GOOGLESHEETS_DELETE_SHEET', { sheet_id: 6 }));
  no(one('GOOGLESHEETS_FORMAT_CELL', { range: 'Comments!A2', bold: true }));
  no(one('GOOGLESHEETS_INSERT_DIMENSION', { sheet_name: 'Posts', dimension: 'COLUMNS' }));
  no(one('GOOGLESHEETS_BATCH_UPDATE', { requests: [] }));
  no(one('GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND', { range: 'Overview!A1', values: [['x']] }));
  no(one('GOOGLEDRIVE_TRASH_FILE', { file_id: T }));
  no(one('GOOGLESHEETS_SPREADSHEETS_SHEETS_COPY_TO', { sheet_id: 1 })); // "spREADsheet" is not a read
  no(one('GOOGLESHEETS_CREATE_SPREADSHEET_COLUMN', { sheet_name: 'Comments' }));
  no(one('GOOGLEDRIVE_UPDATE_FILE_PUT', { file_id: T, name: 'renamed' }));
});

test('other spreadsheets and other tools are left alone', () => {
  ok(G.check(MULTI, { tools: [{ tool_slug: 'GOOGLESHEETS_DELETE_DIMENSION', arguments: { spreadsheet_id: OTHER, dimension: 'COLUMNS' } }] }, [T]));
  ok(G.check('mcp__kestrel__tracker_log', { client: 'Ishit' }, [T]));
  ok(G.check('Bash', { command: `echo ${T}` }, [T]));
  no(G.check(MULTI, { tools: [{ tool_slug: 'GOOGLESHEETS_ADD_SHEET', arguments: { spreadsheet_id: G.TEMPLATE_ID } }] }, [])); // the template is always locked
});

test('raw API calls through the proxy are judged the same way', () => {
  const S = `https://sheets.googleapis.com/v4/spreadsheets/${T}`;
  ok(G.check(PROXY, { method: 'PUT', endpoint: `${S}/values/Comments!J4` }, [T]));
  ok(G.check(PROXY, { method: 'POST', endpoint: `${S}/values/Comments!A1:append` }, [T]));
  ok(G.check(PROXY, { method: 'POST', endpoint: `${S}/values:batchUpdate`, body: { data: [{ range: 'DMs!F2', values: [['Replied']] }] } }, [T]));
  ok(G.check(PROXY, { method: 'POST', endpoint: `${S}:batchUpdate`, body: { requests: [{ deleteDimension: { range: { sheetId: 2, dimension: 'ROWS', startIndex: 3, endIndex: 4 } } }] } }, [T]));
  ok(G.check(PROXY, { method: 'GET', endpoint: `${S}?fields=sheets` }, [T]));
  no(G.check(PROXY, { method: 'PUT', endpoint: `${S}/values/Posts!A1` }, [T]));
  no(G.check(PROXY, { method: 'POST', endpoint: `${S}:batchUpdate`, body: { requests: [{ repeatCell: {} }] } }, [T]));
  no(G.check(PROXY, { method: 'POST', endpoint: `${S}:batchUpdate`, body: { requests: [{ deleteDimension: { range: { sheetId: 1, dimension: 'COLUMNS', startIndex: 0, endIndex: 1 } } }] } }, [T]));
  no(G.check(PROXY, { method: 'PATCH', endpoint: `https://www.googleapis.com/drive/v3/files/${T}`, body: { trashed: true } }, [T]));
  ok(G.check(PROXY, { method: 'POST', endpoint: `https://www.googleapis.com/drive/v3/files/${G.TEMPLATE_ID}/copy`, body: { name: 'Acme' } }, []));
});

test('code run in Composio\'s workbench that touches a tracker: data yes, format no', () => {
  const code = body => G.check(BENCH, { code_to_execute: body }, [T]);
  ok(code(`rows,_=run_composio_tool("GOOGLESHEETS_BATCH_GET",{"spreadsheet_id":"${T}","ranges":["Comments!A1:M500"]})\nrun_composio_tool("GOOGLESHEETS_VALUES_UPDATE",{"spreadsheet_id":"${T}","range":"Comments!J7","values":[["Live"]]})`));
  ok(code(`run_composio_tool("GOOGLESHEETS_SPREADSHEETS_VALUES_APPEND",{"spreadsheetId":"${T}","range":"Posts!A1","values":[["x"]]})`));
  no(code(`proxy_execute("POST","https://sheets.googleapis.com/v4/spreadsheets/${T}:batchUpdate","googlesheets",body={"requests":[{"deleteDimension":{}}]})`));
  no(code(`run_composio_tool("GOOGLESHEETS_DELETE_SHEET",{"spreadsheet_id":"${T}","sheet_id":4})`));
  no(code(`run_composio_tool("GOOGLESHEETS_VALUES_UPDATE",{"spreadsheet_id":"${T}","range":"Comments!A1:M1","values":[["Date"]]})`));
  no(code(`run_composio_tool("GOOGLESHEETS_VALUES_UPDATE",{"spreadsheet_id":"${T}","range":"Overview!B6","values":[["9"]]})`));
  no(code(`proxy_execute("PATCH","https://www.googleapis.com/drive/v3/files/${T}","googledrive",body={"name":"x"})`));
});

test('as a hook: a refused call comes back as a deny with the reason; anything else says nothing', () => {
  const ids = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-guard-')), 'trackers.json');
  fs.writeFileSync(ids, JSON.stringify({ ids: [T] }));
  const run = ev => cp.execFileSync(process.execPath, [path.join(__dirname, '..', 'guard.js'), ids], { input: JSON.stringify(ev), encoding: 'utf8' });
  const out = JSON.parse(run({ tool_name: MULTI, tool_input: { tools: [{ tool_slug: 'GOOGLESHEETS_ADD_SHEET', arguments: { spreadsheet_id: T } }] } }));
  assert.equal(out.hookSpecificOutput.permissionDecision, 'deny');
  assert.match(out.hookSpecificOutput.permissionDecisionReason, /locked format/);
  assert.equal(run({ tool_name: MULTI, tool_input: { tools: [{ tool_slug: 'GOOGLESHEETS_VALUES_UPDATE', arguments: { spreadsheet_id: T, range: 'Comments!J3' } }] } }), '');
});

// ---- the send lock: an email goes out only when the person's own latest message asks to send it
test('emails go out only when the latest message asks to send', () => {
  const SEND = 'mcp__kestrel__email_send';
  const sent = (name, input, ask) => G.check(name, input, [T], ask);
  assert.equal(sent(SEND, { id: 3 }, 'Write Ishit the welcome email'), G.SEND_REASON);
  assert.equal(sent(SEND, { id: 3 }, ''), G.SEND_REASON);
  assert.equal(sent(SEND, { id: 3 }, "looks good but don't send yet"), G.SEND_REASON);
  assert.equal(sent(SEND, { id: 3 }, 'do not send it'), G.SEND_REASON);
  ok(sent(SEND, { id: 3 }, 'Send it'));
  ok(sent(SEND, { id: 3 }, 'yes, go ahead and send both'));
  // drafting and everything else is never held back by it
  ok(sent('mcp__kestrel__email_draft', { client: 'Ishit', kind: 'welcome' }, 'write it'));
  ok(sent('mcp__kestrel__send_lead', { id: 1 }, 'go'));
  // every other way to send mail is locked too
  const gmail = [
    [MULTI, { tools: [{ tool_slug: 'GMAIL_SEND_EMAIL', arguments: { recipient_email: 'a@b.co' } }] }],
    [MULTI, { tools: [{ tool_slug: 'GMAIL_REPLY_TO_THREAD', arguments: {} }] }],
    ['mcp__claude_ai_Composio__COMPOSIO_EXECUTE_TOOL', { tool_slug: 'OUTLOOK_SEND_EMAIL', arguments: {} }],
    [PROXY, { toolkit_slug: 'gmail', method: 'POST', endpoint: '/gmail/v1/users/me/messages/send', body: { raw: 'x' } }],
    [BENCH, { code_to_execute: 'run_composio_tool("GMAIL_SEND_EMAIL", {"recipient_email": "a@b.co"})' }],
    ['mcp__claude_ai_Gmail__send_message', { to: 'a@b.co' }],
  ];
  for (const [n, i] of gmail) { assert.equal(sent(n, i, 'draft it for me'), G.SEND_REASON, n); ok(sent(n, i, 'send it')); }
  ok(sent(MULTI, { tools: [{ tool_slug: 'GMAIL_CREATE_EMAIL_DRAFT', arguments: {} }] }, 'draft it'));
  ok(sent(PROXY, { toolkit_slug: 'gmail', method: 'GET', endpoint: '/gmail/v1/users/me/profile' }, 'who am i'));
});

test('as a hook: the send lock reads what the person typed from the ask file', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'kestrel-guard-'));
  const ids = path.join(dir, 'trackers.json'), ask = path.join(dir, 'ask.json');
  fs.writeFileSync(ids, JSON.stringify({ ids: [T] }));
  const run = (ev, files) => cp.execFileSync(process.execPath, [path.join(__dirname, '..', 'guard.js'), ...files], { input: JSON.stringify(ev), encoding: 'utf8' });
  const ev = { tool_name: 'mcp__kestrel__email_send', tool_input: { id: 1 } };
  fs.writeFileSync(ask, JSON.stringify({ text: 'Write the tracker email for Titru' }));
  assert.equal(JSON.parse(run(ev, [ids, ask])).hookSpecificOutput.permissionDecision, 'deny');
  assert.equal(JSON.parse(run(ev, [ids])).hookSpecificOutput.permissionDecision, 'deny'); // no ask file: locked
  fs.writeFileSync(ask, JSON.stringify({ text: 'Send it' }));
  assert.equal(run(ev, [ids, ask]), '');
});

test('the LinkedIn agent only goes live when the person asks for it', () => {
  const { check, LIVE_REASON } = require('../guard.js');
  const live = 'mcp__kestrel__linkedin_go_live';
  assert.equal(check(live, {}, [], 'how is linkedin doing?'), LIVE_REASON);
  assert.equal(check(live, {}, [], "don't go live yet"), LIVE_REASON);
  assert.equal(check(live, {}, [], 'ok go live on linkedin'), null);
  assert.equal(check('Bash', { command: '.venv/bin/kestrel linkedin live' }, [], 'check status'), LIVE_REASON);
  assert.equal(check('Bash', { command: 'curl -X POST localhost:4510/v1/linkedin/live' }, [], 'check status'), LIVE_REASON);
  assert.equal(check('Bash', { command: 'sed -i "" \'s/"dry_run": true/"dry_run": false/\' ~/.kestrel-app/linkedin/config.json' }, [], 'hm'), LIVE_REASON);
  assert.equal(check('Bash', { command: 'kestrel linkedin status' }, [], 'check status'), null);
  assert.equal(check('Bash', { command: 'ls' }, [], ''), null);
  assert.equal(check('mcp__kestrel__linkedin_dry_run', {}, [], ''), null);
});
