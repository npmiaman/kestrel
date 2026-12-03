// The tracker format lock. Client tracker sheets (and their template) keep one fixed format, Ishit's sheet as of 2 Dec 2026:
// Kestrel's chat may add, update, clear and delete DATA, but never change the format (columns, headers, tabs, formatting,
// validation, merges, the Overview's formulas and layout) unless Aman changes it himself. This runs as a PreToolUse hook on
// every MCP call the chat makes and refuses the ones that would change a tracker's format.
//
// It also holds the send lock (below): no email goes out unless the person's own latest message asks to send.
//
// Run as a hook:  <node> guard.js <trackers.json> <ask.json>   (stdin: the hook's JSON; trackers.json: { "ids": [spreadsheet ids] };
// ask.json: { "text": what the person typed for this run })
const fs = require('fs');

const TEMPLATE_ID = '1wF2eXzf9feii7KsMesfmmP3r1WYCvoQhV9jtDJWj_NU'; // keep in step with kestrel/tracker.py
const OVERVIEW = 'overview';
const DATA_TABS = ['comments', 'posts', 'dms', 'approvals', 'issues', 'subreddits'];
// The only Overview cells anyone types into: this week's plan, the weekly targets, and Pilot setup. Everything else is layout or formulas.
const OVERVIEW_INPUTS = [{ c1: 2, c2: 9, r1: 13, r2: 13 }, { c1: 2, c2: 9, r1: 28, r2: 30 }, { c1: 2, c2: 4, r1: 33, r2: 40 }];
const REASON = 'Blocked: client tracker sheets have a locked format (Aman\'s rule). You can add, update, clear or delete DATA '
  + '(rows below the header in Comments, Posts, DMs, Approvals, Issues, Subreddits, and the Overview\'s input cells: this week\'s plan, '
  + 'weekly targets, Pilot setup), but not change columns, headers, tabs, formatting, validation or the Overview\'s formulas. '
  + 'Tell Aman what you wanted to change and why, and let him decide.';

// ---- A1 ranges ------------------------------------------------------------------------------------------------------
const colNum = s => [...s.toUpperCase()].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1;
// "Overview!C13:J13" -> { sheet: 'overview', c1, c2, r1, r2 } (0-based columns, 1-based rows; open ends are Infinity / 1)
function parseRange(range, defaultSheet = '') {
  let s = decodeURIComponent(String(range || '')).trim(), sheet = defaultSheet;
  const bang = s.lastIndexOf('!');
  if (bang >= 0) { sheet = s.slice(0, bang).replace(/^'|'$/g, '').replace(/''/g, "'"); s = s.slice(bang + 1); }
  else if (/^'.*'$/.test(s) || [OVERVIEW, ...DATA_TABS].includes(s.toLowerCase())) { sheet = s.replace(/^'|'$/g, ''); s = ''; } // a bare sheet name
  const out = { sheet: sheet.trim().toLowerCase(), c1: 0, c2: Infinity, r1: 1, r2: Infinity };
  if (!s) return out;
  const [a, b] = s.split(':');
  const cell = x => { const m = /^([A-Z]*)(\d*)$/i.exec(x || ''); return m ? { c: m[1] ? colNum(m[1]) : null, r: m[2] ? +m[2] : null } : { c: null, r: null }; };
  const p = cell(a), q = b !== undefined ? cell(b) : p;
  out.c1 = p.c ?? 0; out.c2 = q.c ?? (b !== undefined ? Infinity : out.c1);
  out.r1 = p.r ?? 1; out.r2 = q.r ?? (b !== undefined || p.r == null ? Infinity : out.r1);
  return out;
}
// Is writing values into this range only data? (no header row, no Overview layout or formulas, no other tab)
function dataWrite(range, defaultSheet) {
  const r = parseRange(range, defaultSheet);
  if (r.sheet === '' || r.sheet === OVERVIEW) return OVERVIEW_INPUTS.some(z => r.c1 >= z.c1 && r.c2 <= z.c2 && r.r1 >= z.r1 && r.r2 <= z.r2);
  return DATA_TABS.includes(r.sheet) && r.r1 >= 2;
}

// ---- what a call touches ----------------------------------------------------------------------------------------------
const idsIn = (x, ids) => { const s = typeof x === 'string' ? x : JSON.stringify(x || ''); return ids.filter(id => s.includes(id)); };
const rangesOf = a => [a.range, ...(a.ranges || []), ...((a.data || []).map(d => d && d.range))].filter(Boolean);
// Tool names are matched word by word (split on "_"): "spREADsheet" must not count as a read.
const words = slug => new Set(String(slug).toUpperCase().split('_'));
const READ_WORDS = ['GET', 'READ', 'SEARCH', 'LOOKUP', 'QUERY', 'INFO', 'LIST', 'EXPORT', 'DOWNLOAD', 'FIND', 'METADATA', 'ABOUT', 'NAMES'];
const CHANGE_WORDS = ['DELETE', 'UPDATE', 'CLEAR', 'FORMAT', 'CREATE', 'ADD', 'INSERT', 'SET', 'MOVE', 'COPY', 'RENAME', 'TRASH', 'APPEND',
  'UPSERT', 'MERGE', 'UNMERGE', 'SORT', 'REPLACE', 'DUPLICATE', 'HIDE', 'PROTECT', 'RESIZE', 'FREEZE', 'MUTATE', 'EDIT', 'PUT', 'PATCH', 'EMPTY'];
const isRead = slug => { const w = words(slug); return READ_WORDS.some(x => w.has(x)) && !CHANGE_WORDS.some(x => w.has(x)); };
const VALUE_WRITE = /(VALUES_UPDATE|UPDATE_VALUES|BATCH_UPDATE_VALUES|VALUES_BATCH_UPDATE|CLEAR_VALUES|VALUES_CLEAR|BATCH_CLEAR|UPDATE_ROW|UPDATE_CELL)/;
const APPEND = /(APPEND|ADD_ROW|INSERT_ROW_DATA|CREATE_SPREADSHEET_ROW|UPSERT_ROWS?)/;
const DRIVE_OK = /(COPY|PERMISSION|SHARING|SHARE)/; // making a new sheet from the template, sharing it: not format

// A Composio app tool (slug + arguments) on a tracker: null if fine, else why not.
function checkSlug(slug, args) {
  slug = String(slug || '').toUpperCase(); args = args || {};
  if (isRead(slug)) return null;
  if (slug.startsWith('GOOGLEDRIVE_')) return DRIVE_OK.test(slug) ? null : REASON;
  if (APPEND.test(slug)) {
    const r = rangesOf(args)[0] || args.sheet_name || args.sheetName || '';
    return DATA_TABS.includes(parseRange(r).sheet) ? null : REASON;
  }
  if (VALUE_WRITE.test(slug)) {
    const rs = rangesOf(args), sheet = args.sheet_name || args.sheetName || '';
    return rs.length && rs.every(r => dataWrite(r, sheet)) ? null : REASON;
  }
  if (/DELETE_(DIMENSION|ROWS?)/.test(slug)) return rowDelete(args) ? null : REASON;
  return REASON; // anything else on a tracker (formatting, columns, tabs, merges, validation, batchUpdate...) changes its format
}
// deleting whole rows of data: ROWS only, never the header, never on the Overview (sheetId 0 in every copy of the template)
function rowDelete(a) {
  const rg = (a.delete_dimension_request && a.delete_dimension_request.range) || (a.range && typeof a.range === 'object' ? a.range : a);
  const d = rg.dimension || a.dimension;
  const start = rg.startIndex ?? rg.start_index, sheetId = rg.sheetId ?? rg.sheet_id, name = String(a.sheet_name || a.sheetName || '').toLowerCase();
  return String(d || '').toUpperCase() === 'ROWS' && Number(start) >= 1 && sheetId !== 0 && sheetId !== '0' && name !== OVERVIEW;
}
// spreadsheets.batchUpdate requests: only row deletions of data, find/replace and sorting (all data) get through
function checkRequests(reqs) {
  for (const q of reqs || []) {
    const k = Object.keys(q || {})[0];
    if (k === 'deleteDimension' && rowDelete({ range: q.deleteDimension.range, dimension: q.deleteDimension.range && q.deleteDimension.range.dimension })) continue;
    if (k === 'findReplace' || k === 'sortRange') continue;
    return REASON;
  }
  return null;
}
// A raw HTTP call to Google (Composio's proxy): values endpoints are data; :batchUpdate is checked request by request; Drive
// file changes (rename, trash, delete) are refused.
function checkHttp(method, endpoint, body) {
  const url = String(endpoint || ''), m = String(method || 'GET').toUpperCase();
  if (m === 'GET' || m === 'HEAD') return null;
  if (/googleapis\.com\/drive|\/drive\/v\d/.test(url)) return /\/copy\b|\/permissions\b/.test(url) ? null : REASON;
  const v = /\/spreadsheets\/[\w-]+\/values(?::(batchUpdate|batchClear|batchUpdateByDataFilter)|\/([^:?]+)(?::(append|clear))?)/.exec(url);
  if (v) {
    if (v[3] === 'append') return DATA_TABS.includes(parseRange(v[2]).sheet) ? null : REASON;
    if (v[2]) return dataWrite(v[2]) ? null : REASON;
    const rs = v[1] === 'batchClear' ? (body && body.ranges) || [] : ((body && body.data) || []).map(d => d.range);
    return rs.length && rs.every(r => dataWrite(r)) ? null : REASON;
  }
  if (/\/spreadsheets\/[\w-]+:batchUpdate/.test(url)) return checkRequests(body && body.requests);
  return REASON;
}
// Code run in Composio's workbench or remote shell that names a tracker: refused when it does anything structural.
function checkCode(code) {
  const s = String(code || '');
  const slugs = [...s.matchAll(/GOOGLE(?:SHEETS|DRIVE)_[A-Z_]+/g)].map(x => x[0]);
  if (slugs.some(sl => checkSlug(sl, {}) === REASON && !VALUE_WRITE.test(sl) && !APPEND.test(sl) && !/DELETE_(DIMENSION|ROWS?)/.test(sl))) return REASON;
  if (/(?<!values):batchUpdate/.test(s)) return REASON; // spreadsheets.batchUpdate: formatting, columns, tabs...
  if (/drive/i.test(s) && /['"]\s*(PATCH|DELETE)\s*['"]/.test(s)) return REASON; // renaming, trashing or deleting a tracker file
  // only lines that write values are judged (reading a whole tab is fine); appends land below the header, so they're fine too
  const writesValues = VALUE_WRITE.test(s) || /values:batch(Update|Clear)|['"](PUT|POST)['"]/.test(s);
  const writes = s.split('\n').filter(l => !/:append|APPEND|UPSERT|_GET\b|GET_|BATCH_GET|['"]GET['"]/i.test(l)).join('\n');
  if (writesValues) {
    for (const m of writes.matchAll(/'?(Overview|Comments|Posts|DMs|Approvals|Issues|Subreddits)'?!(\$?[A-Z]*\$?\d*(?::\$?[A-Z]*\$?\d*)?)/gi)) {
      if (!dataWrite(`${m[1]}!${m[2].replace(/\$/g, '')}`)) return REASON; // the Overview's layout or a header row
    }
  }
  return null;
}

// ---- the send lock: an email goes out only when Aman's own latest message asks for that send (Aman, 2 Dec 2026) -------------
// Covers Kestrel's email_send, Composio's Gmail/Outlook send, reply and forward tools (direct, multi-execute, the proxy, and code
// in its workbench), and Gmail connectors. Writing drafts is never blocked; only the call that sends.
const SEND_REASON = 'Blocked: emails only go out when Aman asks for that send himself (Aman\'s rule). His latest message doesn\'t ask '
  + 'to send. Show him the email word for word (to, subject, body, attachments) and ask; send it only after he replies telling you to send it.';
const MAIL_SEND = /(GMAIL|OUTLOOK)_\w*(SEND|REPLY|FORWARD)/;
function sendsEmail(toolName, input) {
  const name = String(toolName || ''), i = input || {};
  if (/^mcp__kestrel__email_send$/.test(name)) return true;
  const tool = name.split('__').pop();
  if (/gmail|outlook/i.test(name) && /send|reply|forward/i.test(tool)) return true; // a Gmail or Outlook connector's own tools
  if (!/composio/i.test(name)) return false;
  if (/MULTI_EXECUTE/i.test(name)) return (i.tools || []).some(t => MAIL_SEND.test(String((t || {}).tool_slug || '').toUpperCase()));
  if (/PROXY_EXECUTE/i.test(name)) return String(i.method || 'GET').toUpperCase() !== 'GET' && /\/(messages|drafts)\/send|sendMail|\/reply|\/forward/i.test(String(i.endpoint || ''));
  if (/WORKBENCH|BASH/i.test(name)) { const c = String(i.code_to_execute || i.command || i.code || ''); return MAIL_SEND.test(c.toUpperCase()) || /(messages|drafts)\/send|sendMail/i.test(c); }
  if (/EXECUTE/i.test(name)) return MAIL_SEND.test(String(i.tool_slug || '').toUpperCase());
  return false;
}
// Does what Aman typed ask to send? "send it", "yes, send", "go ahead and send both": yes. "don't send yet", nothing about sending: no.
function askedToSend(text) {
  const t = String(text || '');
  return /\bsend\b/i.test(t) && !/\b(don'?t|do not|never|not|no)\s+(\w+\s+)?send\b/i.test(t);
}

// LinkedIn: turning dry run off makes Kestrel send on Lakshya's and Thea's accounts. Only when the person's latest message asks to go live.
const LIVE_REASON = 'Blocked: the LinkedIn agent only goes live when Aman (or Lakshya) asks for it in their own message, e.g. "go live on LinkedIn". '
  + 'Their latest message doesn\'t. Tell them it is ready and wait for them to say so.';
function goesLive(toolName, input) {
  const name = String(toolName || ''), inp = input || {};
  if (/^mcp__kestrel\w*__linkedin_go_live$/.test(name)) return true;
  if (/^(Bash|mcp__.*(BASH|WORKBENCH|EXECUTE).*)$/i.test(name)) {
    const code = String(inp.command || inp.code_to_execute || inp.code || JSON.stringify(inp));
    return /linkedin\s+live\b|\/v1\/linkedin\/live|go_live\(|"dry_run"\s*:\s*false|dry_run\W+False/i.test(code);
  }
  return false;
}
function askedToGoLive(text) {
  const t = String(text || '');
  return /\blive\b/i.test(t) && !/\b(don'?t|do not|never|not|no)\s+(\w+\s+){0,2}live\b/i.test(t);
}

// The hook's verdict for one tool call: null to let it run, or the reason it's refused. ask: what the person typed for this run.
function check(toolName, input, trackerIds, ask = '') {
  if (sendsEmail(toolName, input) && !askedToSend(ask)) return SEND_REASON;
  if (goesLive(toolName, input) && !askedToGoLive(ask)) return LIVE_REASON;
  const ids = [...new Set([TEMPLATE_ID, ...(trackerIds || [])])].filter(Boolean);
  const name = String(toolName || ''), inp = input || {};
  if (!/composio/i.test(name) || !idsIn(inp, ids).length) return null; // only calls that touch a tracker
  if (/MULTI_EXECUTE/i.test(name)) {
    for (const t of inp.tools || []) if (idsIn(t, ids).length) { const r = checkSlug(t.tool_slug, t.arguments); if (r) return r; }
    return null;
  }
  if (/PROXY_EXECUTE/i.test(name)) return checkHttp(inp.method, inp.endpoint, inp.body);
  if (/WORKBENCH|BASH/i.test(name)) return checkCode(inp.code_to_execute || inp.command || inp.code);
  if (/EXECUTE/i.test(name)) return checkSlug(inp.tool_slug, inp.arguments);
  return null;
}

module.exports = { TEMPLATE_ID, check, parseRange, dataWrite, checkSlug, checkHttp, checkCode, REASON, SEND_REASON, sendsEmail, askedToSend, LIVE_REASON, goesLive, askedToGoLive };

if (require.main === module) { // the hook: deny with a reason Claude reads, or say nothing and let the call run
  let raw = '';
  process.stdin.on('data', d => { raw += d; });
  process.stdin.on('end', () => {
    let ids = [];
    try { ids = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')).ids || []; } catch { /* no list yet: the template is still guarded */ }
    let ask = ''; // what the person typed for this run (written by the panel just before it starts); none: nothing may send
    try { ask = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')).text || ''; } catch { /* sends stay locked */ }
    let ev = {};
    try { ev = JSON.parse(raw); } catch { process.exit(0); }
    const why = check(ev.tool_name, ev.tool_input, ids, ask);
    if (why) process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason: why } }));
    process.exit(0);
  });
}
