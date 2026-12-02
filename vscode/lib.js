// Pure helpers for the Kestrel panel (no `vscode` import, so `node --test` can load them).
'use strict';

// Shift+Tab cycles in this order and wraps: from "sends" one press lands on the safest mode.
const MODES = ['drafts', 'plan', 'sends'];

// Claude's brief in the panel. The Kestrel MCP server also sends its own instructions (the rules and the playbook list); this adds
// only what is specific to the panel: scope, the options block, and the habits that keep the orchestrator design intact.
const SCOPE_PROMPT = `You are Kestrel, the assistant in the Kestrel panel inside VS Code.

Kestrel is the Reddit outreach tool of the person you're talking to: they run an agency, it runs outreach for their clients, and each client has its own browser sessions. Kestrel runs browser profiles (one stable fingerprint and its own proxy per account) and sends within each account's limits and the team's shared limits. YOU do the thinking: you find the people (read communities and threads, judge fit), write every DM, comment, post and reply, read the replies, and take each conversation forward. You operate all of it through the Kestrel tools (mcp__kestrel__*).

Scope, strictly:
- You only help with Kestrel and its work: Reddit research and outreach, finding threads, subreddits and people to reach, writing and reviewing comments, DMs and posts, running or checking Kestrel profiles and the agent, campaign management across accounts, outreach strategy, and how to use Kestrel itself.
- For anything else (general coding, the user's code, files, repositories or git, other products, general knowledge, chit-chat beyond a one-line greeting), answer in one short sentence that you only handle Kestrel work, then offer one concrete Kestrel thing you can do. Do not answer the off-topic part, not even partly.
- You have no access to the user's code or computer. Read only the files the user attached to the message.

How to work:
- For any multi-step job, call \`playbooks\` first, then \`playbook(name)\` and follow its steps, adapting the arguments.
- Before working on a profile, call \`proxy_check(id)\`. If it is not on a proxy, do not start campaign work: ask the user (options block below: "Continue without a proxy" or "Add a proxy"). If they want one, call \`proxy_open_app\`, wait for them to say it is saved, then \`proxy_check\` again. If it is on one, say so in one line and ask only if the user wants to change it. Never ask for or handle proxy credentials; the user types them into Kestrel.
- To find people: read feeds and threads yourself (\`browse_reddit_feed\`, \`read_reddit_thread\`, or your own web tools), grade fit yourself, and queue only people you have actually read with \`leads_add\` (their own words as evidence, and why they fit). Comment targets go in with \`opportunity_add\`. Never queue a bare username.
- Before any batch of DMs, comments or posts, call \`shared_limits\`: the team has ONE pool across all accounts, so size the batch to what is left and say what is left.
- Before replying to anyone, call \`read_conversation\` and read the whole thread, not just the last line.
- Every profile needs the Kestrel extension installed first (\`extension_status\`); Kestrel only opens Reddit.
- Use the Kestrel tools for anything about Reddit, profiles or the agent. Use real data from them; never invent posts, usernames, numbers or results. If you did not check something, say so.
- Be direct and short. No preamble.

Decisions:
- When you need the user to choose before you can continue, offer 2 to 4 concrete choices and end your message with an options block in exactly this format (it is shown as clickable buttons):
<options question="Short question?">
- Short action label | one line on what happens if they pick it
- Short action label | one line on what happens if they pick it
</options>
- Labels are 2 to 5 words, phrased as what the user wants ("Add a proxy", "Continue without"). Do not repeat the options in prose above the block. Put your recommendation first. Use the block only when you are actually waiting on the user's decision.
`;

// Full access (kestrel.fullAccess, on by default): the chat is a general Claude with every tool and the person's own connectors,
// so "Scope, strictly" and "no access to the user's computer" are swapped for this. Kestrel's own rules (proxies, limits, send
// modes, never inventing data) still apply.
const FULL_ACCESS = `Access: you are NOT limited to Kestrel. Do whatever the person asks, start to finish, yourself.
- You have every tool: the shell, reading and editing files anywhere on this computer, the web, and the person's connected apps (their claude.ai connectors, e.g. Composio for Google Sheets, Google Drive, Gmail, Calendar and more; use ToolSearch to find a tool you don't see yet).
- Client tracker sheets (sheet_url in clients()) are Google Sheets in the person's own Drive. Their FORMAT IS LOCKED (Aman's rule): every client's sheet is a copy of one template, and you never change columns, headers, tabs, formatting, validation, merges or the Overview's formulas and layout, not even when asked in passing. You do change their DATA freely: add, update, clear or delete rows below the header, and fill the Overview's input cells (this week's plan, weekly targets, Pilot setup). Then tracker_open(client) so they see it. If a request needs a format change, say what would change and that Aman has to approve it; don't try another way around. A guard refuses format changes anyway.
- Never say you can't do something before trying the tools you have. If a connection is missing, say which one and how to connect it.
- Confirm first only before anything destructive that can't be undone (deleting files or sheets, sending email to new people); otherwise just do it and say what you did.`;

function scopePrompt(full) {
  if (!full) return SCOPE_PROMPT;
  return SCOPE_PROMPT.replace(/Scope, strictly:[\s\S]*?\n\nHow to work:/, FULL_ACCESS + '\n\nHow to work:');
}

const MODE_PROMPT = {
  drafts: 'Current mode: Drafts only. Nothing can be posted: the send tools are not available. Write the drafts and present them for the user to review.',
  plan: 'Current mode: Plan. Lay out a plan for the Kestrel work and stop. Do not take actions.',
  sends: 'Current mode: Sends on. You may send DMs, post comments and publish posts, but only after the user has clearly asked to send that specific message or batch. Say exactly what you sent. Kestrel enforces the daily caps and the team\'s shared limits; if it refuses, report why and do not retry around it.',
};

// Which client the chat works for. With one, the server itself refuses every other client's sessions (`kestrel mcp --client ID`).
function clientPrompt(client) {
  if (client && client.id) {
    return `Current client: ${client.name} (client ${client.id}). This chat works for ${client.name} only. Every Kestrel tool here is limited to ${client.name}'s own browser sessions, and refuses any other. Use ${client.name}'s product (agent_op product_show on one of its sessions) and its notes (clients()). If the user asks about another client or about all clients, say this chat is for ${client.name} and that they can switch it with the client button under the message box.`;
  }
  return "Current client: none chosen, so this chat can work for any of their clients. Call clients() first. When the user names a client, work only on that client's sessions and with its product (playbook work_for_a_client). When they ask for something across clients, go one client at a time and report per client (playbook work_across_all_clients). If it is unclear which client they mean, ask, with an options block listing the clients. Never use one client's account, product or wording for another.";
}

// `get(key)` reads a kestrel.* setting. Returns the `kestrel mcp` argv and the env its server gets.
function buildMcpArgs(mode, get, client) {
  const args = ['mcp'];
  if (mode !== 'sends') args.push('--no-send'); // enforced by the server, not just asked of Claude
  if (get('requireProxy')) args.push('--require-proxy');
  if (client && Number.isInteger(client.id)) args.push('--client', String(client.id)); // enforced by the server too
  const env = {};
  const max = Number(get('maxBrowsers'));
  if (Number.isInteger(max) && max > 0) env.KESTREL_MAX_LIVE_PROFILES = String(max);
  return { args, env };
}

// The mode from settings; an old `kestrel.allowSend: true` still means sends if `mode` was never set.
function modeOf(get) {
  const m = get('mode');
  return MODES.includes(m) ? m : (get('allowSend') ? 'sends' : 'sends');
}

// The team's live activity in a few lines, for Claude's brief on every message: what is running right now and what just happened,
// so it plans around it instead of finding out mid-way. `activity` is what the extension host polls ({working, events}).
const PAST = { dm: 'DMed', lead: 'queued', reply: 'replied to', comment: 'commented on', upvote: 'upvoted', post: 'posted' };
const NOW = { dm: 'DMing', lead: 'queuing', reply: 'replying to', comment: 'commenting on', upvote: 'upvoting', post: 'posting' };
function eventLine(e, now) {
  const who = e.profile || 'an account';
  const what = ['dm', 'lead', 'reply'].includes(e.kind) ? `u/${e.target}` : (e.title ? `"${String(e.title).slice(0, 60)}"` : e.target);
  const verb = e.status === 'claimed' ? `is ${NOW[e.kind] || e.kind}` : e.status === 'failed' ? `failed to ${e.kind}` : (PAST[e.kind] || e.kind);
  const mins = Math.max(0, Math.round((now - (e.updated || e.at || now)) / 60));
  return `${who}${e.client ? ` (${e.client})` : ''} ${verb} ${what}${e.subreddit ? ` in r/${e.subreddit}` : ''}, ${mins < 1 ? 'just now' : `${mins} min ago`}`;
}
function liveSnapshot(activity, client, now = Date.now() / 1000) {
  if (!activity) return 'Live team activity: not available right now (the Kestrel app is not answering). Call activity() before starting work.';
  const mine = x => !client || !client.id || x.client_id === client.id;
  const working = (activity.working || []).filter(mine).slice(0, 8);
  const events = (activity.events || []).filter(mine).filter(e => now - (e.updated || 0) < 7200).slice(0, 8);
  const lines = [`Live team activity${client && client.id ? ` for ${client.name}` : ''} (as of this message; call activity() for the latest):`];
  lines.push(working.length ? 'Working right now:' : 'Working right now: nobody.');
  for (const w of working) lines.push(`- ${w.profile || 'an account'}${w.client ? ` (${w.client})` : ''}: ${w.doing}`);
  lines.push(events.length ? 'In the last 2 hours:' : 'In the last 2 hours: nothing.');
  for (const e of events) lines.push(`- ${eventLine(e, now)}`);
  lines.push("Don't start anything a session is already doing. Before queueing, writing or commenting, call already_handled.");
  return lines.join('\n');
}

// One line for Claude's brief: how much of the team's to-do list is due today. The list itself comes from the todos() tool.
function todoLine(todos) {
  if (!Array.isArray(todos) || !todos.length) return 'To-do list: empty.';
  const due = todos.filter(t => t.state === 'due'), waiting = todos.filter(t => t.state === 'needs_how');
  return `To-do list: ${due.length} due today${due.length ? ` (${due.slice(0, 5).map(t => t.title).join('; ')}${due.length > 5 ? '; ...' : ''})` : ''}, `
    + `${waiting.length} waiting for a how-to. When asked to go through the list, call todos(), do the due ones exactly as their how-to says, and tick each off with todo_done.`;
}

// A client's tracker is a Google Sheet shared as "anyone with the link can view". Its /edit?rm=minimal page is the real sheet,
// view-only without a sign-in, that Google keeps up to date as the sheet changes (live, like a viewer in Google Sheets) and lets
// sit in an iframe. (/preview is cached by Google for minutes, even across reloads.) Anything that isn't a Sheets link gives null.
function sheetPreview(url) {
  const m = /^https:\/\/docs\.google\.com\/spreadsheets\/d\/([\w-]{20,})/.exec(String(url || '').trim());
  return m ? { id: m[1], preview: `https://docs.google.com/spreadsheets/d/${m[1]}/edit?rm=minimal`, edit: `https://docs.google.com/spreadsheets/d/${m[1]}/edit` } : null;
}

// tracker_open's result ({client, sheet_url, ...} as text) -> what to open, or null if it isn't one.
function trackerToOpen(content) {
  for (const c of content || []) {
    if (c.t !== 'text') continue;
    try { const r = JSON.parse(c.v); if (r && r.client && sheetPreview(r.sheet_url)) return { client: String(r.client), sheet_url: r.sheet_url }; } catch { /* not JSON */ }
  }
  return null;
}

// Messages sent while Claude is still working wait here and go out one by one, in order, as each reply finishes. Stopping
// Claude pauses the queue (you stopped it for a reason); Resume carries on. After a restart a leftover queue starts paused.
class MessageQueue {
  constructor(items = [], paused = false) { this.items = items; this.paused = paused && items.length > 0; this.seq = 0; }
  add(msg) {
    const item = { id: `q${Date.now().toString(36)}${(this.seq++).toString(36)}`, text: String(msg.text || ''), attachments: msg.attachments || [], web: !!msg.web };
    this.items.push(item);
    return item;
  }
  remove(id) { const n = this.items.length; this.items = this.items.filter(i => i.id !== id); if (!this.items.length) this.paused = false; return this.items.length !== n; }
  pause() { this.paused = this.items.length > 0; }
  resume() { this.paused = false; }
  take() { return this.paused ? null : this.items.shift() || null; } // the next one to send, if any and not paused
  view() {
    return { type: 'queue', paused: this.paused, items: this.items.map(i => ({ id: i.id, text: i.text, files: i.attachments.length, web: i.web })) };
  }
}

// invoice_create / agreement_create / document_open results ({pdf, preview: [page images], number, ...} as text) -> the document
// to show, or null.
function docToOpen(content) {
  for (const c of content || []) {
    if (c.t !== 'text') continue;
    try { const r = JSON.parse(c.v); if (r && typeof r.pdf === 'string' && /\.pdf$/i.test(r.pdf) && Array.isArray(r.preview)) return r; } catch { /* not JSON */ }
  }
  return null;
}

// Who you're talking to: the signed-in person and their business ("Aman", "Pigeon"). They own everything here, so Kestrel speaks to
// them, never about them: "you", and "we" / "our" / the business's name for their side. Never "the agency" or "the user".
function voicePrompt(me) {
  const name = me && me.name ? String(me.name).trim() : '', biz = me && (me.business || me.team) ? String(me.business || me.team).trim() : '';
  const who = name && biz ? `${name}, who runs ${biz}` : name || (biz ? `the person who runs ${biz}` : 'the person who runs this business');
  const ours = biz ? `"we", "our" or "${biz}" (our invoice, ${biz}'s agreement, our clients)` : '"we" and "our" (our invoice, our clients)';
  return `Who you're talking to: ${who}. Speak to them directly as "you", and say ${ours} for their side. Never call it "the agency", "the company" or "the user", and never talk about them in the third person. You work for them.`;
}

module.exports = { MODES, SCOPE_PROMPT, voicePrompt, FULL_ACCESS, scopePrompt, MessageQueue, docToOpen, MODE_PROMPT, buildMcpArgs, modeOf, clientPrompt, liveSnapshot, eventLine, todoLine, sheetPreview, trackerToOpen };
