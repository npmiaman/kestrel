// Kestrel for VS Code: chat panels that drive the Claude Code CLI with the Kestrel MCP server attached.
// No build step. Each turn runs `claude -p --output-format stream-json`, resuming the chat's session id, and
// forwards the event stream to the webview, which renders it in Kestrel's own UI.
//
//   Store    – every chat on disk (globalStorage/chats/<id>.json + index.json), so history survives closed tabs and restarts
//   Chat     – one conversation: its Claude session id, its event log, and its own `claude` process. Chats run in parallel.
//   Binding  – one webview (an editor tab or the sidebar) and the chat it is showing right now. Switching chats rebinds it.
const vscode = require('vscode');
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const http = require('http');

const cfg = () => vscode.workspace.getConfiguration('kestrel');
const lib = require('./lib');
const attach = require('./attach');
const guard = require('./guard');
const compose = require('./media/compose');
const { SCOPE_PROMPT, MODE_PROMPT, MODES } = lib;

// Claude runs in its own empty folder so it never sees the user's repo, git status or CLAUDE.md files.
const RUN_DIR = path.join(os.tmpdir(), 'kestrel-chat');

// A folder attached as context: the files in it (relative, capped), so Claude knows what there is to Read.
const SKIP_DIRS = new Set(['node_modules', '.git', '.venv', 'dist', '.output', '__pycache__', '.wxt']);
function folderListing(dir, cap = 80) {
  const out = [];
  (function walk(d, rel) {
    let ents = [];
    try { ents = fs.readdirSync(d, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name)); } catch { return; }
    for (const e of ents) {
      if (out.length >= cap) return;
      if (e.isDirectory()) { if (!SKIP_DIRS.has(e.name)) walk(path.join(d, e.name), rel + e.name + '/'); } else out.push(rel + e.name);
    }
  })(dir, '');
  if (out.length >= cap) out.push('… (more files not listed)');
  return out;
}

function resolveKestrel(dir) {
  const set = cfg().get('command');
  if (set) return set;
  for (const p of [path.join(dir, '.venv', 'bin', 'kestrel'), path.join(dir, 'kestrel', '.venv', 'bin', 'kestrel')]) if (fs.existsSync(p)) return p;
  return 'kestrel';
}
const workspaceDir = () => vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || os.homedir();
const mode = () => lib.modeOf(k => cfg().get(k));
const VERSION = require('./package.json').version;
const uiState = running => ({ type: 'state', v: VERSION, running, mode: mode(), model: cfg().get('model') || '' });

// ---------------------------------------------------------------------------------------------------------------------
class Store {
  // Every chat lives in two places: here as JSON files (a cache that works with the app down) and in the Kestrel app's chats
  // database (~/.kestrel-app/chats.db), which is the real history: it outlives this folder and is shared by every VS Code
  // window. sync() merges them both ways; save() writes here at once and sends what's new to the database soon after.
  constructor(dir) {
    this.dir = dir;
    fs.mkdirSync(dir, { recursive: true });
    this.indexPath = path.join(dir, 'index.json');
    this.deletedPath = path.join(dir, 'deleted.json');
    this.index = this.readIndex();
    this.deleted = this.readDeleted();
    for (const id of this.deleted) this.index.delete(id);
    this.timers = new Map();
    this.pushTimers = new Map();
    this.synced = new Map(); // chat id -> how many of its events the database has
    this.remote = null; // the Fleet (talks to the app); set by the Hub
    this.live = id => null; // the open Chat for an id, if this window has it
  }
  readIndex() { const m = new Map(); try { for (const x of JSON.parse(fs.readFileSync(this.indexPath, 'utf8'))) m.set(x.id, x); } catch { /* first run */ } return m; }
  readDeleted() { try { return new Set(JSON.parse(fs.readFileSync(this.deletedPath, 'utf8'))); } catch { return new Set(); } }
  file(id) { return path.join(this.dir, `${id}.json`); }
  load(id) {
    try { return JSON.parse(fs.readFileSync(this.file(id), 'utf8')).log || []; } catch { return []; }
  }
  // Another VS Code window may have added or deleted chats since this one loaded: merge before writing, never overwrite theirs.
  writeIndex() {
    for (const id of this.readDeleted()) this.deleted.add(id);
    for (const [id, m] of this.readIndex()) {
      const mine = this.index.get(id);
      if (!this.deleted.has(id) && (!mine || (m.updated || 0) > (mine.updated || 0)) && fs.existsSync(this.file(id))) this.index.set(id, m);
    }
    for (const id of this.deleted) this.index.delete(id);
    fs.writeFileSync(this.indexPath, JSON.stringify([...this.index.values()]));
    fs.writeFileSync(this.deletedPath, JSON.stringify([...this.deleted].slice(-2000)));
  }
  save(chat, now) { // debounced per chat; `now` flushes immediately (end of turn, deactivate)
    if (!chat.meta.title) return; // a chat joins history once it has a first message
    this.index.set(chat.id, chat.meta);
    clearTimeout(this.timers.get(chat.id));
    const write = () => {
      this.timers.delete(chat.id);
      fs.writeFileSync(this.file(chat.id), JSON.stringify({ meta: chat.meta, log: chat.log }));
      this.writeIndex();
    };
    if (now) write(); else this.timers.set(chat.id, setTimeout(write, 600));
    clearTimeout(this.pushTimers.get(chat.id));
    this.pushTimers.set(chat.id, setTimeout(() => { this.pushTimers.delete(chat.id); this.push(chat.id, chat.meta, chat.log, chat).catch(() => {}); }, now ? 0 : 1500));
  }
  // Send a chat's new events to the database (all of them when it has none, or the log was trimmed or got out of step).
  async push(id, meta, log, chat) {
    if (!this.remote) return;
    const have = this.synced.get(id);
    let start = have === undefined || (chat && chat.resync) || have > log.length ? 0 : have;
    let r = await this.remote.request('PUT', `/v1/chats/${encodeURIComponent(id)}`, { meta, start, events: log.slice(start) });
    if (r && r.need_from !== undefined) r = await this.remote.request('PUT', `/v1/chats/${encodeURIComponent(id)}`, { meta, start: 0, events: log });
    if (r && r.deleted) { this.dropLocal(id); return; } // deleted in another window
    if (r && typeof r.events === 'number') { this.synced.set(id, r.events); if (chat) chat.resync = false; }
  }
  dropLocal(id) {
    clearTimeout(this.timers.get(id)); this.timers.delete(id);
    this.deleted.add(id); this.index.delete(id);
    try { fs.unlinkSync(this.file(id)); } catch { }
    this.writeIndex();
  }
  remove(id) {
    this.dropLocal(id);
    if (this.remote) this.remote.request('DELETE', `/v1/chats/${encodeURIComponent(id)}`).catch(() => {}); // retried by sync() if the app is down
  }
  // Merge with the database: take chats it has that are newer or missing here, send it the ones it's missing or that are newer
  // here, and apply deletions both ways. Returns true when this window's history changed.
  async sync() {
    if (!this.remote) return false;
    const remote = await this.remote.request('GET', '/v1/chats?all=1');
    let changed = false;
    const seen = new Set();
    for (const r of remote || []) {
      seen.add(r.id);
      if (r.deleted) { if (this.index.has(r.id) && !this.live(r.id)?.running) { this.dropLocal(r.id); changed = true; } else this.deleted.add(r.id); continue; }
      if (this.deleted.has(r.id)) { await this.remote.request('DELETE', `/v1/chats/${encodeURIComponent(r.id)}`).catch(() => {}); continue; }
      const mine = this.index.get(r.id);
      if (!mine || (r.updated || 0) > (mine.updated || 0)) {
        if (this.live(r.id)) continue; // open here: this window's copy wins and is pushed as it changes
        const full = await this.remote.request('GET', `/v1/chats/${encodeURIComponent(r.id)}`);
        const meta = { ...full.meta }; delete meta.events;
        fs.writeFileSync(this.file(r.id), JSON.stringify({ meta, log: full.log }));
        this.index.set(r.id, meta); this.synced.set(r.id, full.log.length); changed = true;
      } else if ((mine.updated || 0) > (r.updated || 0) || r.events !== (this.synced.get(r.id) ?? r.events)) {
        const live = this.live(r.id);
        await this.push(r.id, mine, live ? live.log : this.load(r.id), live);
      } else this.synced.set(r.id, r.events);
    }
    for (const [id, meta] of this.index) { // here but not in the database yet (made while the app was down, or before it had one)
      if (seen.has(id)) continue;
      const live = this.live(id);
      this.synced.delete(id);
      await this.push(id, meta, live ? live.log : this.load(id), live);
    }
    if (changed) this.writeIndex();
    return changed;
  }
  list() { return [...this.index.values()].sort((a, b) => b.updated - a.updated); }
}

// ---------------------------------------------------------------------------------------------------------------------
class Chat {
  constructor(hub, meta, log) {
    this.hub = hub;
    this.meta = meta; // { id, title, sessionId, created, updated, cwd }
    this.log = log || [];
    this.views = new Set(); // Bindings currently showing this chat
    this.proc = null;
    this.queue = new lib.MessageQueue(meta.queue || [], (meta.queue || []).length > 0); // a queue left from before a restart waits for Resume
  }
  queueChanged() {
    this.meta.queue = this.queue.items; this.meta.queuePaused = this.queue.paused;
    this.hub.store.save(this);
    this.post(this.queue.view());
  }
  runNext() { // the next queued message, if Claude is free and the queue isn't paused
    if (this.proc) return;
    const n = this.queue.take();
    this.queueChanged();
    if (n) this.send(n.text, { attachments: n.attachments, web: n.web });
  }
  get id() { return this.meta.id; }
  get running() { return !!this.proc; }

  post(msg) { for (const b of this.views) b.webview.postMessage(msg); }
  emit(msg) {
    this.log.push(msg); if (this.log.length > 4000) { this.log.shift(); this.resync = true; } // trimmed: the database gets the whole log next
    this.post(msg);
    this.meta.updated = Date.now();
    this.hub.store.save(this);
  }
  state() { this.post(uiState(this.running)); }

  stop() { if (this.proc) { this.stoppedByUser = true; this.proc.kill('SIGINT'); } }

  kestrelCmd() { return resolveKestrel(this.meta.cwd || workspaceDir()); }
  // Kestrel resolves its default profile folder from its working directory, so it keeps running in its project folder
  // (the one holding .venv/bin/kestrel) even though Claude itself runs in RUN_DIR.
  kestrelDir(cmd) {
    const m = cmd.match(/^(.*)\/\.venv\/bin\/kestrel$/);
    return m ? m[1] : (this.meta.cwd || workspaceDir());
  }

  // opts.attachments: [{ kind: 'file', path, label } | { kind: 'snippet', label, text, lang }]; opts.web: allow WebSearch/WebFetch
  send(text, opts = {}) {
    text = (text || '').trim();
    const atts = (opts.attachments || []).filter(a => a && a.label);
    if (!text && !atts.length) return;
    if (this.proc) { this.queue.add({ text, attachments: atts, web: opts.web }); this.queueChanged(); return; } // Claude is busy: it goes next
    if (!this.meta.title) { this.meta.title = (text || atts.map(a => a.label).join(', ')).replace(/\s+/g, ' ').slice(0, 80); this.hub.titleChanged(this); }
    this.emit({ type: 'user', text, attachments: atts.map(a => ({ kind: a.kind, label: a.label, path: a.path, read: a.read })), web: !!opts.web });
    let prompt = text;
    if (atts.length) {
      prompt += '\n\nAttached by the user:';
      for (const a of atts) {
        if (a.kind === 'file') { if (a.read === undefined) Object.assign(a, attach.prepare(a.path)); prompt += '\n' + attach.promptLine(a); }
        else if (a.kind === 'folder') prompt += `\n- Folder: ${a.path} (you cannot list folders; read the files you need with the Read tool). Files in it:\n${folderListing(a.path).map(f => `  ${f}`).join('\n')}`;
        else prompt += `\n- ${a.label}:\n\`\`\`${a.lang || ''}\n${a.text}\n\`\`\``;
      }
    }
    const c = cfg();
    const m = mode();
    const client = this.meta.client || null; // which client this chat works for (null: any of them)
    const { args: mcpArgs, env: mcpEnv } = lib.buildMcpArgs(m, k => c.get(k), client);
    const pcmd = this.kestrelCmd();
    const mcpConfig = JSON.stringify({ mcpServers: { kestrel: { command: '/bin/sh', args: ['-c', 'cd "$0" && exec "$@"', this.kestrelDir(pcmd), pcmd, ...mcpArgs], env: mcpEnv } } });
    // Old chats were started in the workspace folder; their Claude sessions only resume from there.
    if (!this.meta.runDir) this.meta.runDir = this.meta.sessionId ? (this.meta.cwd || workspaceDir()) : RUN_DIR;
    fs.mkdirSync(this.meta.runDir, { recursive: true });
    const attDirs = [...new Set(atts.filter(a => a.kind === 'file' || a.kind === 'folder')
      .flatMap(a => (a.kind === 'folder' ? [a.path] : [path.dirname(a.path), a.read ? path.dirname(a.read) : null]).filter(Boolean)))];
    // Full access (default): every Claude Code tool, the person's own MCP servers and claude.ai connectors, and no permission
    // prompts (a -p run can't ask). Off: only Kestrel's server, Read (+ web on request), and the configured permission mode.
    const full = c.get('fullAccess') !== false;
    const access = full
      ? ['--mcp-config', mcpConfig, '--permission-mode', m === 'plan' ? 'plan' : 'bypassPermissions']
      : ['--mcp-config', mcpConfig, '--strict-mcp-config', // only Kestrel's MCP server, none of the user's others
        '--tools', ['Read', 'ToolSearch'].concat(opts.web ? ['WebSearch', 'WebFetch'] : []).join(','), // no Bash/Edit/Write/Grep...
        '--allowedTools', ['mcp__kestrel', 'Read'].concat(opts.web ? ['WebSearch', 'WebFetch'] : []).join(','),
        '--setting-sources', 'local', '--permission-mode', m === 'plan' ? 'plan' : c.get('permissionMode')];
    // The guard (guard.js) runs on every MCP call in both modes: the tracker format lock, and the send lock, which lets an email go
    // only when what the person typed for this run asks to send. Their words alone go in the file, never the attachments.
    access.push('--settings', JSON.stringify({ hooks: { PreToolUse: [{ matcher: 'mcp__.*|Bash', hooks: [{ type: 'command', command: this.hub.guardCommand(this.meta.id, text) }] }] } }));
    const args = ['-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages', ...access,
      '--system-prompt', lib.scopePrompt(full) + '\n' + lib.voicePrompt(this.hub.fleet.me) + '\n' + MODE_PROMPT[m] + '\n' + lib.clientPrompt(client) + '\n\n' + lib.liveSnapshot(this.hub.fleet.activity, client) + '\n\n' + lib.todoLine(this.hub.fleet.todos),
      '--disable-slash-commands'];
    for (const d of attDirs) args.push('--add-dir', d);
    if (c.get('showThinking')) args.push('--thinking-display', 'summarized'); // streams Claude's reasoning summary as thinking_delta
    const model = c.get('model');
    if (model) args.push('--model', model);
    if (this.meta.sessionId) args.push('--resume', this.meta.sessionId);
    args.push(...c.get('extraArgs'));
    args.push(prompt);
    this.turnT0 = Date.now();
    this.tok = { done: 0, doneThink: 0, est: 0 };

    let proc;
    try { proc = cp.spawn(c.get('claudePath') || 'claude', args, { cwd: this.meta.runDir, env: { ...process.env, CLAUDE_CODE_DISABLE_AUTO_MEMORY: '1' }, stdio: ['ignore', 'pipe', 'pipe'] }); }
    catch (e) { return this.emit({ type: 'error', text: String(e) }); }
    this.proc = proc;
    this.state(); this.hub.historyChanged();

    let buf = '', err = '';
    proc.stdout.on('data', d => {
      buf += d;
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
        if (line) this.handle(line);
      }
    });
    proc.stderr.on('data', d => { err += d; });
    proc.on('error', e => {
      this.emit({ type: 'error', text: e.code === 'ENOENT' ? `Couldn't find the Claude Code CLI ("${c.get('claudePath')}"). Set kestrel.claudePath.` : String(e) });
    });
    proc.on('close', code => {
      this.proc = null;
      if (code && code !== 130 && err.trim()) this.emit({ type: 'error', text: err.trim().slice(-800) });
      this.emit({ type: 'done', ms: Date.now() - this.turnT0, tokens: this.tok.done, thinking: this.tok.doneThink });
      this.hub.store.save(this, true);
      this.state(); this.hub.historyChanged();
      if (this.stoppedByUser) this.queue.pause(); // stopped on purpose: hold the rest until Resume
      this.stoppedByUser = false;
      this.runNext();
    });
  }

  handle(line) {
    let ev;
    try { ev = JSON.parse(line); } catch { return; }
    if (ev.session_id && ev.session_id !== this.meta.sessionId && ev.type !== 'stream_event') {
      this.meta.sessionId = ev.session_id;
      this.hub.store.save(this);
    }
    if (ev.type === 'system' && ev.subtype === 'init') {
      const p = (ev.mcp_servers || []).find(s => s.name === 'kestrel');
      this.emit({ type: 'init', model: ev.model, kestrel: p ? p.status : 'missing',
        tools: (ev.tools || []).filter(t => t.startsWith('mcp__kestrel__')).length });
    } else if (ev.type === 'stream_event') {
      const x = ev.event || {}, d = x.delta;
      if (x.type === 'message_start') this.tok.est = 0;
      else if (x.type === 'content_block_start' && x.content_block?.type === 'text') this.post({ type: 'blockStart' });
      else if (x.type === 'content_block_start' && x.content_block?.type === 'thinking') { this.thinkT0 = Date.now(); this.post({ type: 'thinkStart' }); }
      else if (x.type === 'content_block_delta' && d?.type === 'text_delta') { this.post({ type: 'delta', text: d.text }); this.bump(d.text); }
      else if (x.type === 'content_block_delta' && d?.type === 'thinking_delta') { this.post({ type: 'thinkDelta', text: d.thinking }); this.bump(d.thinking); }
      else if (x.type === 'content_block_delta' && d?.type === 'input_json_delta') this.bump(d.partial_json);
      else if (x.type === 'message_delta' && x.usage) {
        const out = x.usage.output_tokens || 0, th = x.usage.output_tokens_details?.thinking_tokens || 0;
        this.tok.done += out; this.tok.doneThink += th; this.tok.est = 0;
        if (th) this.emit({ type: 'thinkTokens', n: th });
        this.emitTokens();
      }
    } else if (ev.type === 'assistant') {
      for (const b of ev.message?.content || []) {
        if (b.type === 'text') this.emit({ type: 'text', text: b.text });
        else if (b.type === 'tool_use') { (this.toolNames = this.toolNames || new Map()).set(b.id, b.name); this.emit({ type: 'tool', id: b.id, name: b.name, input: b.input }); }
        else if (b.type === 'thinking') this.emit({ type: 'thought', text: b.thinking || '', ms: this.thinkT0 ? Date.now() - this.thinkT0 : 0 });
      }
    } else if (ev.type === 'user') {
      for (const b of ev.message?.content || []) {
        if (b.type !== 'tool_result') continue;
        const content = normalize(b.content);
        this.emit({ type: 'toolResult', id: b.tool_use_id, error: !!b.is_error, content });
        // tracker_open: Claude asked to show a client's tracker sheet, so open it in its own tab (Claude itself can't read it)
        if (!b.is_error && this.toolNames?.get(b.tool_use_id) === 'mcp__kestrel__tracker_open') {
          const s = lib.trackerToOpen(content);
          if (s) this.hub.openSheet(s.client, s.sheet_url);
        }
        // invoice_create / agreement_create / document_open: show the document's preview in its own tab
        if (!b.is_error && /^mcp__kestrel__(invoice_create|agreement_create|document_open)$/.test(this.toolNames?.get(b.tool_use_id) || '')) {
          const d = lib.docToOpen(content);
          if (d) this.hub.openDocument(d);
        }
      }
    } else if (ev.type === 'result') {
      this.emit({ type: 'result', cost: ev.total_cost_usd, ms: ev.duration_ms, tokens: this.tok.done, thinking: this.tok.doneThink, error: ev.is_error ? (ev.result || 'error') : null });
    }
  }

  bump(s) { // live estimate while a message streams (~4 chars/token), replaced by the exact count at message end
    this.tok.est += (s || '').length / 4;
    if (!this.lastTokPost || Date.now() - this.lastTokPost > 150) this.emitTokens();
  }
  emitTokens() {
    this.lastTokPost = Date.now();
    this.post({ type: 'tokens', out: Math.round(this.tok.done + this.tok.est), thinking: this.tok.doneThink });
  }
}

// ---------------------------------------------------------------------------------------------------------------------
class Binding {
  constructor(hub, webview, panel) {
    this.hub = hub; this.webview = webview; this.panel = panel; this.chat = null;
    webview.onDidReceiveMessage(m => this.onMessage(m));
  }
  bind(chat) {
    if (this.chat) this.chat.views.delete(this);
    this.chat = chat;
    chat.views.add(this);
    this.webview.postMessage({ type: 'reset' });
    this.webview.postMessage({ type: 'chatInfo', id: chat.id, title: chat.meta.title || '' });
    for (const e of chat.log) this.webview.postMessage(e);
    this.webview.postMessage(uiState(chat.running));
    this.webview.postMessage(chat.queue.view());
    this.webview.postMessage({ type: 'fleet', ...this.hub.fleet.state });
    this.webview.postMessage({ type: 'clients', clients: this.hub.fleet.clients });
    this.webview.postMessage({ type: 'client', client: chat.meta.client || null });
    if (this.hub.fleet.activity) this.webview.postMessage({ type: 'activity', ...this.hub.fleet.activity });
    this.webview.postMessage(this.hub.historyMsg(this));
    this.retitle();
  }
  retitle() {
    const t = this.chat?.meta.title || '';
    if (this.panel) this.panel.title = t ? `Kestrel · ${t.slice(0, 28)}` : 'Kestrel';
    this.webview.postMessage({ type: 'title', title: t });
  }
  onMessage(m) {
    const chat = this.chat;
    if (m.type === 'ready') { if (chat) this.bind(chat); }
    else if (m.type === 'send') chat?.send(m.text, { attachments: m.attachments, web: m.web });
    else if (m.type === 'setClient' && chat) {
      // From the next message on, this chat works for that client only (or for any, with null). The server enforces it.
      const pick = this.hub.fleet.clients.find(x => x.id === m.id);
      const was = chat.meta.client ? chat.meta.client.id : null;
      chat.meta.client = pick ? { id: pick.id, name: pick.name } : null;
      chat.post({ type: 'client', client: chat.meta.client });
      if ((pick ? pick.id : null) !== was) { // in the transcript too, so it's clear which client each part of the chat was for
        chat.emit({ type: 'clientNote', text: pick ? `Now working for ${pick.name} only` : 'Now working across all clients' });
      } else this.hub.store.save(chat);
    }
    else if (m.type === 'createClient' && chat) {
      const name = String(m.name || '').trim().slice(0, 80);
      if (!name) return;
      this.hub.fleet.createClient(name).then(c => {
        chat.meta.client = c;
        chat.post({ type: 'client', client: c });
        chat.emit({ type: 'clientNote', text: `Added the client ${c.name}. Now working for ${c.name} only` });
      }, e => this.webview.postMessage({ type: 'clientError', text: e.message }));
    }
    else if (m.type === 'setModel') cfg().update('model', m.model || '', vscode.ConfigurationTarget.Global).then(() => this.hub.broadcastState());
    else if (m.type === 'atQuery') this.hub.atItems(m.q || '').then(items => this.webview.postMessage({ type: 'atItems', seq: m.seq, items }));
    else if (m.type === 'pickFiles') this.hub.pickFiles().then(items => items.length && this.webview.postMessage({ type: 'attach', items }));
    else if (m.type === 'upload') { // files dropped on or pasted into the panel: their bytes, saved where Claude can read them
      const items = [], errors = [];
      for (const f of m.files || []) {
        try { items.push(attach.fileAttachment(attach.saveUpload(this.hub.uploadsDir(), f.name, f.data), f.name)); } catch (e) { errors.push(String(e.message || e)); }
      }
      if (items.length) this.webview.postMessage({ type: 'attach', items });
      if (errors.length) this.webview.postMessage({ type: 'attachError', text: errors.join(' ') });
    }
    else if (m.type === 'openAttachment') { // a click on an attachment chip: images open in the panel's viewer, other files in VS Code
      const p = String(m.path || ''), shown = attach.viewable(p, m.read);
      if (shown) {
        try { this.webview.postMessage({ type: 'imageView', label: String(m.label || path.basename(p)), src: attach.dataUrl(shown) }); }
        catch (e) { vscode.window.showWarningMessage(`Couldn't open ${path.basename(p)}: ${e.message}`); }
      } else if (p && fs.existsSync(p)) vscode.commands.executeCommand(fs.statSync(p).isDirectory() ? 'revealInExplorer' : 'vscode.open', vscode.Uri.file(p));
      else vscode.window.showWarningMessage(`${m.label || 'That file'} isn't on this computer any more.`);
    }
    else if (m.type === 'attachUris') { // dragged from VS Code's Explorer or an editor tab: files and folders already on disk
      const items = [];
      for (const u of m.uris || []) {
        let p; try { p = vscode.Uri.parse(String(u)).fsPath; } catch { continue; }
        if (!p || !fs.existsSync(p)) continue;
        items.push(fs.statSync(p).isDirectory() ? { kind: 'folder', path: p, label: path.basename(p) + '/' } : attach.fileAttachment(p));
      }
      if (items.length) this.webview.postMessage({ type: 'attach', items });
    }
    else if (m.type === 'pickContext') this.hub.pickContext().then(items => items.length && this.webview.postMessage({ type: 'attach', items }));
    else if (m.type === 'stop') chat?.stop();
    else if (m.type === 'unqueue' && chat) { chat.queue.remove(String(m.id)); chat.queueChanged(); }
    else if (m.type === 'resumeQueue' && chat) { chat.queue.resume(); chat.runNext(); }
    else if (m.type === 'new') this.bind(this.hub.newChat());
    else if (m.type === 'newTab') this.hub.openPanel(this.hub.newChat());
    else if (m.type === 'open') { const c = this.hub.getChat(m.id); if (c) this.bind(c); }
    else if (m.type === 'delete') this.hub.deleteChat(m.id);
    else if (m.type === 'rename' && chat) {
      const t = String(m.title || '').replace(/\s+/g, ' ').trim().slice(0, 120);
      if (t && t !== chat.meta.title) { chat.meta.title = t; chat.meta.updated = Date.now(); this.hub.store.save(chat, true); this.hub.titleChanged(chat); }
    }
    else if (m.type === 'reload') vscode.commands.executeCommand('workbench.action.reloadWindow');
    else if (m.type === 'openApp') vscode.env.openExternal(vscode.Uri.parse(`http://127.0.0.1:${appPort()}/`));
    else if (m.type === 'openSheet') this.hub.openSheet(String(m.name || ''), String(m.url || ''));
    else if (m.type === 'documents') Promise.all([this.hub.fleet.getJson('/v1/documents?limit=500'), this.hub.fleet.getJson('/v1/documents/trash').catch(() => [])])
      .then(([items, trash]) => this.webview.postMessage({ type: 'documents', items, trash }), () => {});
    else if (m.type === 'backups') this.hub.fleet.getJson('/v1/backups').then(data => this.webview.postMessage({ type: 'backups', data }),
      e => this.webview.postMessage({ type: 'backups', error: String(e.message || e) }));
    else if (m.type === 'backupNow') this.hub.fleet.request('POST', '/v1/backups/now', undefined, 120000).then(data => {
      this.webview.postMessage({ type: 'backups', data }); vscode.window.setStatusBarMessage('Kestrel backed up', 4000);
    }, e => this.webview.postMessage({ type: 'backups', error: `The backup didn't finish: ${e.message || e}` }));
    else if (m.type === 'revealBackups') this.hub.fleet.request('POST', '/v1/backups/reveal').catch(() => {});
    else if (m.type === 'trashAction') this.hub.trashAction(String(m.op), Number(m.id));
    else if (m.type === 'clientContact') this.hub.editContact(Number(m.cid));
    else if (m.type === 'clientEmail') this.hub.emailClient(Number(m.cid));
    else if (m.type === 'linkedin') this.hub.linkedin(String(m.op || ''), String(m.urn || ''), String(m.file || '')).then(() => this.onMessage({ type: 'dashboard' }));
    else if (m.type === 'deleteDocument') this.hub.deleteDocument(Number(m.id)).then(gone => {
      if (gone) { this.onMessage({ type: 'documents' }); this.onMessage({ type: 'dashboard' }); }
    });
    else if (m.type === 'renameDocument') this.hub.renameDocument(Number(m.id));
    else if (m.type === 'revealDocument') this.hub.fleet.getJson(`/v1/documents/${Number(m.id)}`).then(d => vscode.commands.executeCommand('revealFileInOS', vscode.Uri.file(d.pdf)), () => {});
    else if (m.type === 'openDocument') this.hub.fleet.getJson(`/v1/documents/${Number(m.id)}`).then(d => this.hub.openDocument(d),
      e => vscode.window.showWarningMessage(`Couldn't open that document: ${e.message || e}`));
    else if (m.type === 'todo') { // the Home view's to-do list: add an item, or tick one off / back on (a person ticking it says "done by hand")
      const f = this.hub.fleet;
      const call = m.op === 'add' ? f.request('POST', '/v1/todos', { title: String(m.title || '').slice(0, 200) })
        : f.request('PATCH', `/v1/todos/${Number(m.id)}`, m.op === 'done' ? { done: true, note: 'Done by hand' } : { done: false });
      call.then(() => this.onMessage({ type: 'dashboard' }), e => this.webview.postMessage({ type: 'dashboard', error: String(e.message || e) }));
    }
    else if (m.type === 'bulkSessions') { // the Home view's "Add sessions": a proxy list pasted into the panel goes straight to Kestrel
      const body = { proxies: String(m.proxies || ''), name: String(m.name || ''), proxy_name: String(m.proxy_name || '') };
      this.hub.fleet.request('POST', `/v1/clients/${Number(m.cid)}/sessions`, body).then(
        r => { this.webview.postMessage({ type: 'bulkResult', ok: true, created: r.created }); this.onMessage({ type: 'dashboard' }); },
        e => this.webview.postMessage({ type: 'bulkResult', ok: false, error: String(e.message || e) }));
    }
    else if (m.type === 'dashboard') { // the Home view asks for everything at a glance; it re-asks every few seconds while it's open
      this.hub.fleet.getJson('/v1/dashboard').then(d => this.webview.postMessage({ type: 'dashboard', data: d }),
        e => this.webview.postMessage({ type: 'dashboard', error: e.signin ? 'Sign in to Kestrel to see the dashboard.' : e.code === 'ECONNREFUSED' ? 'The Kestrel app is starting…' : String(e.message || e) }));
    }
    else if (m.type === 'setMode' || m.type === 'cycleMode') {
      const next = m.type === 'setMode' ? m.mode : MODES[(MODES.indexOf(mode()) + 1) % MODES.length];
      if (MODES.includes(next)) cfg().update('mode', next, vscode.ConfigurationTarget.Global).then(() => this.hub.broadcastState());
    }
  }
  dispose() { if (this.chat) this.chat.views.delete(this); this.hub.bindings.delete(this); }
}

// ---------------------------------------------------------------------------------------------------------------------
// ---------------------------------------------------------------------------------------------------------------------
// Watches the Kestrel app from the extension host (not through Claude): is it up, is someone signed in, how many browsers run,
// and is any running profile without a proxy. Loopback only, direct (no proxy), key from `kestrel apikey`. Feeds the header
// chip and "Stop agents". When nothing answers, it starts the app itself (kestrel.autoStartApp), at most once a minute.
const appPort = () => Number(process.env.KESTREL_APP_PORT) || 4510;
const START_GAP_MS = 60000;
const LIVE_EVERY_MS = 5000; // live activity: a session's status changes every few seconds
// Wait this long after the app first stops answering before starting it, so a supervisor that restarts it (launchd, systemd)
// gets there first and two copies don't fight over the port.
const DOWN_GRACE_MS = 12000;
class Fleet {
  constructor(hub) { this.hub = hub; this.key = null; this.state = { up: false, signin: false, running: 0, noProxy: 0 }; this.timer = null; this.profiles = []; this.lastStart = 0; this.downSince = 0; this.recheck = null; this.clients = []; this.activity = null; this.liveTimer = null; }
  start() { this.poll(); this.timer = setInterval(() => this.poll(), 20000); this.liveTimer = setInterval(() => this.pollActivity(), LIVE_EVERY_MS); }
  stop() { clearInterval(this.timer); clearInterval(this.liveTimer); clearTimeout(this.recheck); }
  // What every session is doing and what the team just did (last 2 hours), for the panel's live drawer and Claude's brief.
  async pollActivity() {
    if (!this.state.up || this.state.signin) return;
    try {
      const r = await this.getJson(`/v1/activity?after=${Date.now() / 1000 - 7200}&limit=60`);
      try { this.todos = await this.getJson('/v1/todos'); this.hub.maybeAutoRunTodos?.(); } catch { /* an older app: no to-do list */ }
      const next = { working: r.working || [], events: (r.events || []).slice(0, 40), at: r.now };
      const same = this.activity && JSON.stringify([next.working, next.events]) === JSON.stringify([this.activity.working, this.activity.events]);
      this.activity = next;
      if (!same) this.hub.broadcastActivity?.();
    } catch { /* the next poll tries again */ }
  }
  kestrel() { return resolveKestrel(workspaceDir()); }
  // Start `kestrel app --no-window` detached, so it outlives VS Code. If another copy (e.g. launchd's) wins the port, this one just exits.
  ensureApp(now = Date.now()) {
    if (cfg().get('autoStartApp') === false) return false;
    if (!this.downSince) this.downSince = now;
    if (now - this.downSince < DOWN_GRACE_MS) { clearTimeout(this.recheck); this.recheck = setTimeout(() => this.poll(), DOWN_GRACE_MS + 500); return false; }
    if (now - this.lastStart < START_GAP_MS) return false;
    this.lastStart = now;
    try {
      const p = cp.spawn(this.kestrel(), ['app', '--no-window', '--port', String(appPort())], { cwd: workspaceDir(), detached: true, stdio: 'ignore' });
      p.on('error', () => {}); p.unref();
    } catch { return false; }
    clearTimeout(this.recheck); this.recheck = setTimeout(() => this.poll(), 6000);
    return true;
  }
  apiKey() {
    if (this.key) return Promise.resolve(this.key);
    return new Promise(res => cp.execFile(this.kestrel(), ['apikey'], { timeout: 8000, cwd: workspaceDir() }, (e, out) => { this.key = e ? null : String(out).trim().split('\n').pop(); res(this.key); }));
  }
  profilesNow() { return this.getJson('/v1/profiles'); }
  getJson(path) { return this.request('GET', path); }
  async request(method, path, payload, timeout = 4000) {
    const key = await this.apiKey();
    if (!key) throw new Error('no key');
    const data = payload === undefined ? null : JSON.stringify(payload);
    return new Promise((res, rej) => {
      const headers = { 'X-API-Key': key, ...(data ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) } : {}) };
      const r = http.request({ host: '127.0.0.1', port: appPort(), path, method, headers, timeout }, resp => {
        let b = ''; resp.on('data', d => { b += d; });
        resp.on('end', () => {
          let body = null; try { body = JSON.parse(b); } catch {}
          if (resp.statusCode === 200 && body) return res(body);
          // The app answers but no account is signed in: it's up, the person has to sign in. Any other 401 is a stale key.
          if (resp.statusCode === 401 && body?.detail === 'not signed in') return rej(Object.assign(new Error('not signed in'), { signin: true }));
          if (resp.statusCode === 401) this.key = null;
          rej(Object.assign(new Error(typeof body?.detail === 'string' ? body.detail : 'status ' + resp.statusCode), { status: resp.statusCode }));
        });
      });
      r.on('timeout', () => r.destroy(new Error('timeout'))); r.on('error', rej);
      r.end(data || undefined);
    });
  }
  async poll() {
    this.hub.store?.sync().then(changed => { if (changed) this.hub.historyChanged(); }, () => {}); // chats <-> the app's database
    let next;
    try {
      this.profiles = await this.profilesNow();
      const live = this.profiles.filter(p => p.running);
      next = { up: true, signin: false, running: live.length, noProxy: live.filter(p => !p.proxy_host).length };
      this.downSince = 0;
      try { this.me = await this.getJson('/v1/whoami'); } catch {} // who the chat talks to ("Aman", "Pigeon")
      try { // the clients, for the composer's client picker
        const cs = (await this.getJson('/v1/clients')).map(c => ({ id: c.id, name: c.name, sheet_url: c.sheet_url || '' })); // sheet_url: for the tracker lock
        if (JSON.stringify(cs) !== JSON.stringify(this.clients)) { this.clients = cs; this.hub.broadcastClients?.(); }
      } catch {}
    } catch (e) {
      this.profiles = [];
      next = e.signin ? { up: true, signin: true, running: 0, noProxy: 0 } : { up: false, signin: false, running: 0, noProxy: 0 };
      if (e.signin) this.downSince = 0;
      if (e.code === 'ECONNREFUSED') this.ensureApp();
    }
    if (JSON.stringify(next) !== JSON.stringify(this.state)) { this.state = next; this.hub.broadcastFleet(); }
  }
  // "/client new Acme" in a panel: make the client in the Kestrel app and refresh the list every panel shows.
  async createClient(name) {
    try {
      const c = await this.request('POST', '/v1/clients', { name });
      await this.poll();
      if (!this.clients.some(x => x.id === c.id)) { this.clients = [...this.clients, { id: c.id, name: c.name }]; this.hub.broadcastClients?.(); }
      return { id: c.id, name: c.name };
    } catch (e) {
      if (e.status === 403) throw new Error('Only owners and admins can add clients. Ask one to add it on the Clients page.');
      if (e.status === 409) throw new Error(`There is already a client called "${name}". Pick it with /client ${name}.`);
      if (e.signin || e.code === 'ECONNREFUSED') throw new Error('The Kestrel app is not ready (signed out or not running), so the client could not be added.');
      throw e;
    }
  }
  // Stop every agent that is running (the browsers stay open): the same as `kestrel agent detach ID`. Returns how many it asked.
  async stopAgents() {
    await this.poll();
    const live = this.profiles.filter(p => p.running);
    await Promise.all(live.map(p => new Promise(res => cp.execFile(this.kestrel(), ['agent', 'detach', String(p.id)], { timeout: 20000, cwd: workspaceDir() }, () => res()))));
    return live.length;
  }
}

class Hub {
  constructor(context) {
    this.context = context;
    this.store = new Store(path.join(context.globalStorageUri.fsPath, 'chats'));
    this.chats = new Map(); // live chats (loaded or created this session)
    this.bindings = new Set();
    this.lastPanel = null;
    this.lastEditor = vscode.window.activeTextEditor;
    this.fleet = new Fleet(this);
    this.store.remote = this.fleet; this.store.live = id => this.chats.get(id);
    context.subscriptions.push(vscode.window.onDidChangeActiveTextEditor(ed => { if (ed) this.lastEditor = ed; }));
  }
  newChat() {
    const now = Date.now();
    const chat = new Chat(this, { id: crypto.randomUUID(), title: '', sessionId: null, created: now, updated: now, cwd: workspaceDir() }, []);
    this.chats.set(chat.id, chat);
    return chat;
  }
  getChat(id) {
    if (this.chats.has(id)) return this.chats.get(id);
    const meta = this.store.index.get(id);
    if (!meta) return null;
    const chat = new Chat(this, { ...meta }, this.store.load(id));
    this.chats.set(id, chat);
    return chat;
  }
  deleteChat(id) {
    const chat = this.chats.get(id);
    if (chat) { chat.stop(); for (const b of [...chat.views]) b.bind(this.newChat()); this.chats.delete(id); }
    this.store.remove(id);
    this.historyChanged();
  }
  historyMsg(binding) {
    return { type: 'history', current: binding.chat?.id, items: this.store.list().map(m => ({
      id: m.id, title: m.title, updated: m.updated, running: !!this.chats.get(m.id)?.running,
      open: !!this.chats.get(m.id)?.views.size, client: (m.client && m.client.name) || null,
      queued: (this.chats.get(m.id)?.queue.items.length) || 0,
    })) };
  }
  historyChanged() {
    clearTimeout(this.histTimer);
    this.histTimer = setTimeout(() => { for (const b of this.bindings) b.webview.postMessage(this.historyMsg(b)); }, 100);
  }
  // The guard (guard.js) runs as a hook on every MCP call a chat makes. The tracker format lock reads the clients' tracker sheet
  // ids from a file kept here, refreshed before each run (the template is locked even without it). The send lock reads what the
  // person typed for this run from asks/<chat id>.json, written here just before the run starts.
  guardCommand(chatId, typed) {
    const file = path.join(this.context.globalStorageUri.fsPath, 'trackers.json');
    const ask = path.join(this.context.globalStorageUri.fsPath, 'asks', `${String(chatId || 'chat').replace(/[^\w-]/g, '_')}.json`);
    try { fs.mkdirSync(path.dirname(ask), { recursive: true }); fs.writeFileSync(ask, JSON.stringify({ text: String(typed || ''), at: Date.now() })); } catch { /* no file: sends stay locked */ }
    const ids = (this.fleet.clients || []).map(c => (lib.sheetPreview(c.sheet_url) || {}).id).filter(Boolean);
    try { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, JSON.stringify({ ids, at: Date.now() })); } catch { /* the template is still guarded */ }
    const q = s => `'${String(s).replace(/'/g, `'\\''`)}'`;
    return `ELECTRON_RUN_AS_NODE=1 ${q(process.execPath)} ${q(path.join(__dirname, 'guard.js'))} ${q(file)} ${q(ask)}`;
  }
  uploadsDir() { const d = path.join(this.context.globalStorageUri.fsPath, 'uploads'); fs.mkdirSync(d, { recursive: true }); return d; }
  async pickFiles() {
    const uris = await vscode.window.showOpenDialog({ canSelectMany: true, openLabel: 'Attach to Kestrel chat' });
    return (uris || []).map(u => attach.fileAttachment(u.fsPath));
  }
  // The `@` picker: the editor's selection and file, the web token, then workspace folders and files, ranked for what was typed.
  async workspaceRels() {
    if (this._rels && Date.now() - this._rels.at < 20000) return this._rels.list;
    const files = await vscode.workspace.findFiles('**/*', '**/{node_modules,.git,.venv,dist,.output,__pycache__,.wxt}/**', 5000);
    const list = files.map(f => vscode.workspace.asRelativePath(f, false));
    this._rels = { at: Date.now(), list };
    return list;
  }
  async atItems(q) {
    const items = [], low = q.toLowerCase(), ed = this.lastEditor;
    if (!q || 'browser'.startsWith(low)) items.push({ kind: 'web', name: 'browser:', dir: 'let Claude browse the web' });
    if (ed && !ed.document.isClosed && ed.document.uri.scheme === 'file') {
      const rel = vscode.workspace.asRelativePath(ed.document.uri), sel = ed.selection;
      if (sel && !sel.isEmpty && (!q || 'selection'.startsWith(low))) items.push({ kind: 'selection', name: 'Current selection', dir: `${rel}:${sel.start.line + 1}-${sel.end.line + 1}`,
        label: `${path.basename(rel)}:${sel.start.line + 1}-${sel.end.line + 1}`, text: ed.document.getText(sel).slice(0, 20000), lang: ed.document.languageId });
      if (!q || 'file'.startsWith(low) || 'current'.startsWith(low)) items.push({ kind: 'file', name: path.basename(rel), dir: 'current file', path: ed.document.uri.fsPath, label: path.basename(rel) });
    }
    const root = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
    if (root) for (const it of compose.rankContext(await this.workspaceRels(), q, 60)) {
      items.push({ ...it, path: path.join(root, it.rel), label: it.kind === 'folder' ? it.name + '/' : it.name });
    }
    return items.slice(0, 70);
  }
  async pickContext() {
    const ed = this.lastEditor; // the webview has focus now, so remember the last real text editor
    const items = [];
    if (ed && !ed.document.isClosed) {
      const rel = vscode.workspace.asRelativePath(ed.document.uri);
      const sel = ed.selection;
      if (sel && !sel.isEmpty) items.push({ label: '$(selection) Current selection', description: `${rel}:${sel.start.line + 1}-${sel.end.line + 1}`, pick: () => ({
        kind: 'snippet', label: `${path.basename(rel)}:${sel.start.line + 1}-${sel.end.line + 1}`, text: ed.document.getText(sel).slice(0, 20000), lang: ed.document.languageId }) });
      if (ed.document.uri.scheme === 'file') items.push({ label: '$(file) Current file', description: rel, pick: () => ({ kind: 'file', path: ed.document.uri.fsPath, label: path.basename(rel) }) });
    }
    const files = await vscode.workspace.findFiles('**/*', '**/{node_modules,.git,.venv,dist,.output,__pycache__}/**', 3000);
    if (items.length) items.push({ label: 'Workspace files', kind: vscode.QuickPickItemKind.Separator });
    for (const f of files.sort((a, b) => a.fsPath.localeCompare(b.fsPath))) {
      const rel = vscode.workspace.asRelativePath(f);
      items.push({ label: path.basename(rel), description: path.dirname(rel) === '.' ? '' : path.dirname(rel), pick: () => ({ kind: 'file', path: f.fsPath, label: path.basename(rel) }) });
    }
    const picked = await vscode.window.showQuickPick(items, { canPickMany: true, placeHolder: 'Add context to this Kestrel chat', matchOnDescription: true });
    return (picked || []).filter(p => p.pick).map(p => p.pick());
  }
  broadcastFleet() { for (const b of this.bindings) b.webview.postMessage({ type: 'fleet', ...this.fleet.state }); }
  broadcastClients() { for (const b of this.bindings) b.webview.postMessage({ type: 'clients', clients: this.fleet.clients }); }
  broadcastActivity() { for (const b of this.bindings) b.webview.postMessage({ type: 'activity', ...(this.fleet.activity || {}) }); }
  broadcastState() { for (const b of this.bindings) b.webview.postMessage(uiState(!!b.chat?.running)); }
  titleChanged(chat) { for (const b of chat.views) b.retitle(); this.historyChanged(); }

  html(webview) {
    const nonce = crypto.randomBytes(16).toString('hex');
    const u = f => webview.asWebviewUri(vscode.Uri.joinPath(this.context.extensionUri, 'media', f));
    return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${webview.cspSource} data:; font-src ${webview.cspSource}; style-src ${webview.cspSource}; script-src 'nonce-${nonce}';">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="${u('main.css')}"></head>
<body><div id="app"></div><script nonce="${nonce}" src="${u('tools.js')}"></script><script nonce="${nonce}" src="${u('compose.js')}"></script><script nonce="${nonce}" src="${u('main.js')}"></script></body></html>`;
  }
  webviewOptions() { return { enableScripts: true, localResourceRoots: [vscode.Uri.joinPath(this.context.extensionUri, 'media')] }; }

  adoptPanel(panel, chat) {
    panel.iconPath = { light: vscode.Uri.joinPath(this.context.extensionUri, 'media', 'kestrel-light.svg'), dark: vscode.Uri.joinPath(this.context.extensionUri, 'media', 'kestrel-dark.svg') };
    panel.webview.options = this.webviewOptions();
    panel.webview.html = this.html(panel.webview);
    const b = new Binding(this, panel.webview, panel);
    this.bindings.add(b);
    b.bind(chat);
    this.lastPanel = panel;
    panel.onDidChangeViewState(e => { if (e.webviewPanel.active) this.lastPanel = panel; });
    panel.onDidDispose(() => { b.dispose(); if (this.lastPanel === panel) this.lastPanel = null; this.historyChanged(); });
    this.historyChanged();
    return b;
  }
  // Every day, the first time VS Code is on and the app answers: if something on the to-do list is due, Claude goes through it in a
  // tab of its own. Once a day (VS Code reloads a lot), only when something is due, never while you're mid-way through a list.
  maybeAutoRunTodos(now = new Date()) {
    if (cfg().get('autoRunTodos') === false || this.autoRunning) return false;
    const today = `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`;
    if (this.context.globalState.get('kestrel.todosRanOn') === today) return false;
    const due = (this.fleet.todos || []).filter(t => t.state === 'due');
    if (!due.length) return false;
    this.autoRunning = true;
    this.context.globalState.update('kestrel.todosRanOn', today); // before starting: a second VS Code window won't start it again
    const chat = this.newChat();
    this.openPanel(chat, { focus: false });
    chat.send(`Go through today's to-do list (${due.length} due). Do only the due ones, exactly as their how-to says, tick each off with a note, then tell me in a few lines what you did and anything that needs me.`);
    this.autoRunning = false;
    return true;
  }
  // A client's tracker sheet in its own tab: the real Google Sheet, read-only, with a button to open it in Google Sheets to edit.
  openSheet(name, url) {
    const s = lib.sheetPreview(url);
    if (!s) { vscode.window.showWarningMessage(`${name || 'This client'} has no tracker sheet yet.`); return; }
    this.sheets = this.sheets || new Map();
    const old = this.sheets.get(s.id);
    if (old) { old.reveal(); return; }
    const panel = vscode.window.createWebviewPanel('kestrel.sheet', `${name} tracker`, vscode.ViewColumn.Active, { enableScripts: true, retainContextWhenHidden: true });
    panel.iconPath = { light: vscode.Uri.joinPath(this.context.extensionUri, 'media', 'kestrel-light.svg'), dark: vscode.Uri.joinPath(this.context.extensionUri, 'media', 'kestrel-dark.svg') };
    panel.webview.html = sheetHtml(name, s, crypto.randomBytes(16).toString('hex'));
    panel.webview.onDidReceiveMessage(m => { if (m.type === 'openSheetExternal') vscode.env.openExternal(vscode.Uri.parse(s.edit)); });
    panel.onDidDispose(() => this.sheets.delete(s.id));
    this.sheets.set(s.id, panel);
  }
  // An invoice or agreement in its own tab: its pages as images (VS Code can't show PDFs), with Open PDF and Show in Finder.
  openDocument(d) {
    const pages = (d.preview || []).filter(p => fs.existsSync(p));
    this.docs = this.docs || new Map();
    const old = this.docs.get(d.pdf);
    if (old) { old.webview.html = documentHtml(d, pages, crypto.randomBytes(16).toString('hex')); old.reveal(); return; }
    const panel = vscode.window.createWebviewPanel('kestrel.document', d.number || d.file_name || 'Document', vscode.ViewColumn.Active, { enableScripts: true, retainContextWhenHidden: true });
    panel.iconPath = { light: vscode.Uri.joinPath(this.context.extensionUri, 'media', 'kestrel-light.svg'), dark: vscode.Uri.joinPath(this.context.extensionUri, 'media', 'kestrel-dark.svg') };
    panel.webview.html = documentHtml(d, pages, crypto.randomBytes(16).toString('hex'));
    panel.webview.onDidReceiveMessage(m => {
      if (m.type === 'openPdf') vscode.env.openExternal(vscode.Uri.file(d.pdf));
      else if (m.type === 'reveal') vscode.commands.executeCommand('revealFileInOS', vscode.Uri.file(d.pdf));
      else if (m.type === 'savePdf') this.downloadPdf(d);
      else if (m.type === 'deleteDoc' && d.id) this.deleteDocument(d.id);
    });
    panel.onDidDispose(() => this.docs.delete(d.pdf));
    this.docs.set(d.pdf, panel);
  }
  // Delete a document: asks first (VS Code's own dialog, the panel can't show one), then the PDF goes to Kestrel's documents
  // trash and the record is hidden; an open preview of it closes. Resolves true when it was deleted.
  async deleteDocument(id) {
    let d;
    try { d = await this.fleet.getJson(`/v1/documents/${id}`); } catch (e) { vscode.window.showWarningMessage(`Couldn't find that document: ${e.message || e}`); return false; }
    const what = `${d.kind === 'invoice' ? 'invoice' : 'agreement'} ${d.number} for ${d.client}`;
    const pick = await vscode.window.showWarningMessage(`Delete ${what}?`, { modal: true,
      detail: `Move to trash keeps a copy of ${d.file_name} you can restore from Documents → Trash. Delete for good erases the file.${d.kind === 'invoice' ? ' Either way its number won\'t be used again.' : ''}` },
      'Move to trash', 'Delete for good');
    if (pick !== 'Move to trash' && pick !== 'Delete for good') return false;
    try { await this.fleet.request('DELETE', `/v1/documents/${id}${pick === 'Delete for good' ? '?forever=1' : ''}`); } catch (e) { vscode.window.showErrorMessage(`Couldn't delete ${what}: ${e.message || e}`); return false; }
    const tab = this.docs && this.docs.get(d.pdf);
    if (tab) tab.dispose();
    for (const b of this.bindings) { b.onMessage({ type: 'documents' }); b.onMessage({ type: 'dashboard' }); }
    vscode.window.setStatusBarMessage(`Deleted ${what}`, 4000);
    return true;
  }
  // A client's point of contact (who our emails go to): two input boxes, saved on the client.
  async editContact(cid) {
    let c;
    try { c = (await this.fleet.getJson('/v1/clients')).find(x => x.id === cid); } catch (e) { vscode.window.showWarningMessage(`Couldn't load the client: ${e.message || e}`); return; }
    if (!c) return;
    const name = await vscode.window.showInputBox({ title: `${c.name}'s point of contact`, prompt: 'Their name', value: c.poc_name || '', ignoreFocusOut: true });
    if (name === undefined) return;
    const email = await vscode.window.showInputBox({ title: `${c.name}'s point of contact`, prompt: 'Their email', value: c.poc_email || '', ignoreFocusOut: true,
      validateInput: v => (!v.trim() || /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.trim()) ? null : "That isn't an email address") });
    if (email === undefined) return;
    try { await this.fleet.request('PATCH', `/v1/clients/${cid}`, { poc_name: name.trim(), poc_email: email.trim() }); }
    catch (e) { vscode.window.showErrorMessage(`Couldn't save the contact: ${e.message || e}`); return; }
    for (const b of this.bindings) b.onMessage({ type: 'dashboard' });
  }
  // Can Kestrel send from aman@trypigeon.in? If it has no mailbox password (or Hostinger turned it down), ask for it in a hidden
  // box; Kestrel checks it with Hostinger before keeping it in the Keychain. Resolves true when sending works.
  async mailReady() {
    let st;
    try { st = await this.fleet.request('GET', '/v1/email/status', undefined, 60000); } catch (e) { vscode.window.showWarningMessage(`Couldn't check email: ${e.message || e}`); return false; }
    for (let tries = 0; !st.connected; tries++) {
      if (st.has_password && !/password/.test(st.problem) || tries >= 3) { vscode.window.showWarningMessage(`Can't send email: ${st.problem}`); return false; }
      const pw = await vscode.window.showInputBox({ title: `Password for ${st.from}`, password: true, ignoreFocusOut: true,
        prompt: st.has_password ? `${st.problem}. Enter the current Hostinger mailbox password.` : 'Your Hostinger mailbox password, once. Kestrel checks it and keeps it in this Mac\'s Keychain.' });
      if (!pw) return false;
      try { st = await this.fleet.request('POST', '/v1/email/password', { password: pw }, 60000); }
      catch (e) { st = { from: st.from, has_password: false, connected: false, problem: String(e.message || e) }; vscode.window.showWarningMessage(st.problem); }
    }
    return true;
  }
  // Email a client's point of contact: pick which email, read the whole thing, and only "Send" sends it (from aman@trypigeon.in).
  // The LinkedIn agent's buttons on Home. Going live sends on Lakshya's and Thea's accounts, so it asks first; the app refuses
  // anyway while Lakshya's own agent is still sending (only one agent per account).
  async linkedin(op, urn, file = '') {
    if (op === 'open_list') { if (file) vscode.env.openExternal(vscode.Uri.file(file)); return; } // opens in Excel or Numbers
    const what = { start: 'Starting the LinkedIn agent', stop: 'Stopping the LinkedIn agent', login: 'Opening the LinkedIn sign-in windows',
      live: 'Turning LinkedIn sending on', dry: 'Back to dry run', win_done: 'Done', approve_list: 'Marking the list done' }[op];
    if (!what) return;
    if (op === 'live') {
      const ok = await vscode.window.showWarningMessage('Go live on LinkedIn?', { modal: true,
        detail: "Kestrel will start sending on Lakshya's and Thea's accounts: replies, follow-ups, openers, lists. Make sure Lakshya's own agent "
          + 'and his cloud tasks are stopped first, or people get every message twice. (Kestrel refuses if it has seen them send in the last 48 hours.)' }, 'Go live');
      if (ok !== 'Go live') return;
    }
    try {
      const r = await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: what }, () =>
        this.fleet.request('POST', `/v1/linkedin/${op}`, op === 'win_done' ? { urn } : op === 'approve_list' ? { file } : {}, 60000));
      const res = r && r.result;
      if (op === 'login') vscode.window.showInformationMessage((res || []).join(' ') || 'Sign-in windows open.');
      else if (op !== 'win_done' && typeof res === 'string') vscode.window.showInformationMessage(`LinkedIn: ${res}`);
    } catch (e) { vscode.window.showErrorMessage(String(e.message || e)); }
  }

  async emailClient(cid) {
    let c;
    try { c = (await this.fleet.getJson('/v1/clients')).find(x => x.id === cid); } catch (e) { vscode.window.showWarningMessage(`Couldn't load the client: ${e.message || e}`); return; }
    if (!c) return;
    if (!(await this.mailReady())) return;
    const pick = await vscode.window.showQuickPick([
      { label: 'Agreement and invoice', description: 'the first email: both PDFs attached', kind: 'welcome' },
      { label: 'Tracker link', description: 'after they pay: the live tracker and a time for the onboarding call', kind: 'tracker' },
    ], { title: `Email ${c.name}${c.poc_name ? ` (${c.poc_name})` : ''}`, placeHolder: 'Which email?' });
    if (!pick) return;
    let e;
    try { e = await this.fleet.request('POST', `/v1/clients/${cid}/emails`, { kind: pick.kind }); }
    catch (x) { vscode.window.showWarningMessage(String(x.message || x)); return; }
    const att = e.documents.length ? 'Attached: the agreement and invoice (PDF)\n' : '';
    const go = await vscode.window.showInformationMessage(`Send this to ${e.to_name} <${e.to_email}>?`,
      { modal: true, detail: `From: aman@trypigeon.in\nSubject: ${e.subject}\n${att}\n${e.body}` }, 'Send');
    if (go !== 'Send') { vscode.window.setStatusBarMessage('Not sent', 4000); return; }
    try {
      await vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: `Sending to ${e.to_email}...` },
        () => this.fleet.request('POST', `/v1/emails/${e.id}/send`, undefined, 180000));
    } catch (x) { vscode.window.showErrorMessage(String(x.message || x)); return; }
    vscode.window.showInformationMessage(`Sent to ${e.to_name} (${e.to_email}).`);
    for (const b of this.bindings) { b.onMessage({ type: 'documents' }); b.onMessage({ type: 'dashboard' }); }
  }
  // Rename a document from the Home list: its PDF file gets the new name (the number inside it stays).
  async renameDocument(id) {
    let d;
    try { d = await this.fleet.getJson(`/v1/documents/${id}`); } catch (e) { vscode.window.showWarningMessage(`Couldn't find that document: ${e.message || e}`); return; }
    const stem = d.file_name.replace(/\.pdf$/i, '');
    const name = await vscode.window.showInputBox({ title: `Rename ${d.kind} ${d.number}`, value: stem, valueSelection: [0, stem.length], ignoreFocusOut: true,
      prompt: 'The new name for the PDF (.pdf is added). The number inside it stays the same.', validateInput: v => (v.trim() ? null : 'Give it a name') });
    if (name === undefined || name.trim() === stem) return;
    let r;
    try { r = await this.fleet.request('PATCH', `/v1/documents/${id}`, { name: name.trim() }); } catch (e) { vscode.window.showErrorMessage(`Couldn't rename it: ${e.message || e}`); return; }
    const tab = this.docs && this.docs.get(d.pdf);
    if (tab) { tab.dispose(); this.openDocument(r); }
    for (const b of this.bindings) { b.onMessage({ type: 'documents' }); b.onMessage({ type: 'dashboard' }); }
    vscode.window.setStatusBarMessage(`Renamed to ${r.file_name}`, 4000);
  }
  // The trash: restore a document to its client's folder, erase one for good, or empty it (both erasing ones ask first).
  async trashAction(op, id) {
    try {
      if (op === 'restore') {
        const d = await this.fleet.request('POST', `/v1/documents/${id}/restore`);
        vscode.window.setStatusBarMessage(`Restored ${d.number} to ${d.client}'s folder`, 4000);
      } else if (op === 'erase') {
        const pick = await vscode.window.showWarningMessage('Delete this copy for good?', { modal: true, detail: "The PDF is erased and can't be restored." }, 'Delete for good');
        if (pick !== 'Delete for good') return false;
        await this.fleet.request('DELETE', `/v1/documents/${id}/file`);
      } else if (op === 'empty') {
        const pick = await vscode.window.showWarningMessage('Empty the trash?', { modal: true, detail: "Every PDF in the trash is erased and can't be restored." }, 'Empty trash');
        if (pick !== 'Empty trash') return false;
        await this.fleet.request('DELETE', '/v1/documents/trash');
      }
    } catch (e) { vscode.window.showErrorMessage(`Couldn't do that: ${e.message || e}`); return false; }
    for (const b of this.bindings) { b.onMessage({ type: 'documents' }); b.onMessage({ type: 'dashboard' }); }
    return true;
  }
  // Download PDF: a Save dialog that starts in Downloads with the document's own name; the copy keeps the original untouched.
  async downloadPdf(d) {
    const name = d.file_name || path.basename(d.pdf);
    if (!fs.existsSync(d.pdf)) { vscode.window.showWarningMessage(`${name} isn't on this computer any more. Ask Kestrel to make it again.`); return; }
    const downloads = path.join(os.homedir(), 'Downloads');
    const to = await vscode.window.showSaveDialog({ defaultUri: vscode.Uri.file(path.join(fs.existsSync(downloads) ? downloads : os.homedir(), name)),
      filters: { PDF: ['pdf'] }, saveLabel: 'Download', title: `Download ${name}` });
    if (!to) return;
    const dest = to.fsPath.toLowerCase().endsWith('.pdf') ? to.fsPath : to.fsPath + '.pdf';
    try { fs.copyFileSync(d.pdf, dest); } catch (e) { vscode.window.showErrorMessage(`Couldn't save ${name}: ${e.message}`); return; }
    const pick = await vscode.window.showInformationMessage(`Downloaded ${path.basename(dest)}.`, 'Show in Finder', 'Open');
    if (pick === 'Show in Finder') vscode.commands.executeCommand('revealFileInOS', vscode.Uri.file(dest));
    else if (pick === 'Open') vscode.env.openExternal(vscode.Uri.file(dest));
  }
  openPanel(chat, opts = {}) {
    // New sessions open as another tab next to the existing Kestrel tabs; only the first one opens beside the editor.
    const anchor = this.lastPanel || [...this.bindings].map(b => b.panel).filter(Boolean).pop();
    const column = anchor?.viewColumn ?? vscode.ViewColumn.Beside;
    const panel = vscode.window.createWebviewPanel('kestrel.panel', 'Kestrel', { viewColumn: column, preserveFocus: opts.focus === false },
      { ...this.webviewOptions(), retainContextWhenHidden: true });
    return this.adoptPanel(panel, chat);
  }
  activeBinding() {
    for (const b of this.bindings) if (b.panel && b.panel === this.lastPanel) return b;
    return [...this.bindings].pop();
  }
}

function documentHtml(d, pages, nonce) {
  const e = x => String(x ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const imgs = pages.map((p, i) => `<img src="data:image/png;base64,${fs.readFileSync(p).toString('base64')}" alt="Page ${i + 1} of ${e(d.file_name)}" draggable="false">`).join('');
  const miss = (d.missing || []).length ? `<div class="miss">Missing: ${e(d.missing.join(', '))}. Ask Kestrel to fill them in and make it again.</div>` : '';
  const ico = path => `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round">${path}</svg>`;
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';">
<style>html,body{margin:0;height:100%;background:var(--vscode-editor-background);color:var(--vscode-foreground);font:13px var(--vscode-font-family)}
body{display:flex;flex-direction:column}
.bar{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;padding:6px 12px;border-bottom:1px solid var(--vscode-panel-border);background:var(--vscode-editor-background)}
.bar b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;max-width:100%}.bar .st{opacity:.65;white-space:nowrap}.sp{flex:1}
button{display:inline-flex;align-items:center;gap:6px;background:var(--vscode-button-secondaryBackground);color:var(--vscode-button-secondaryForeground);border:0;border-radius:4px;padding:4px 10px;font:inherit;cursor:pointer;white-space:nowrap}
button:hover{background:var(--vscode-button-secondaryHoverBackground)}
button.pri{background:var(--vscode-button-background);color:var(--vscode-button-foreground)}button.pri:hover{background:var(--vscode-button-hoverBackground)}
.zoom{display:inline-flex;align-items:center;gap:2px}.zoom button{padding:4px 8px;min-width:28px;justify-content:center}
#pct{min-width:52px;justify-content:center;font-variant-numeric:tabular-nums}
.miss{margin:10px 12px 0;padding:8px 12px;border-radius:6px;border:1px solid var(--vscode-editorWarning-foreground,#c90);color:var(--vscode-editorWarning-foreground,#c90)}
#view{flex:1;overflow:auto;padding:16px}
.pages{display:flex;flex-direction:column;gap:16px;width:max-content;min-width:100%;align-items:center}
.pages img{display:block;height:auto;background:#fff;box-shadow:0 2px 14px rgba(0,0,0,.35);border-radius:2px;user-select:none}
.none{padding:40px;text-align:center;opacity:.7}</style></head><body>
<div class="bar"><b>${e(d.file_name || d.number)}</b><span class="st">${e([d.kind, d.status, pages.length ? `${pages.length} page${pages.length === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · '))}</span><div class="sp"></div>
<span class="zoom" role="group" aria-label="Zoom"><button id="out" title="Zoom out (Ctrl/Cmd -)" aria-label="Zoom out">${ico('<path d="M3.5 8h9"/>')}</button><button id="pct" title="Back to fit (Ctrl/Cmd 0)">Fit</button><button id="in" title="Zoom in (Ctrl/Cmd +)" aria-label="Zoom in">${ico('<path d="M3.5 8h9M8 3.5v9"/>')}</button></span>
<button id="save" class="pri" title="Save a copy of the PDF (to Downloads, or anywhere you choose)">${ico('<path d="M8 2.5v8M4.5 7L8 10.5 11.5 7"/><path d="M2.5 11v2.5h11V11"/>')}Download PDF</button>
<button id="pdf">${ico('<path d="M9 3h4v4M13 3L7.5 8.5"/><path d="M11.5 9.5v3.5h-8.5v-8.5h3.5"/>')}Open PDF</button>
<button id="reveal">${ico('<path d="M2 4.5h4l1.2 1.5H14v7H2z"/>')}Show in Finder</button>
${d.id ? `<button id="del" title="Delete this document (it goes to Kestrel's documents trash)">${ico('<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 8.5h5.6l.7-8.5"/>')}Delete</button>` : ''}</div>${miss}
<div id="view"><div class="pages">${imgs || '<div class="none">No preview: the PDF is missing. Ask Kestrel to make it again.</div>'}</div></div>
<script nonce="${nonce}">
const vs = acquireVsCodeApi();
document.getElementById('pdf').onclick = () => vs.postMessage({ type: 'openPdf' });
document.getElementById('save').onclick = () => vs.postMessage({ type: 'savePdf' });
const del = document.getElementById('del'); if (del) del.onclick = () => vs.postMessage({ type: 'deleteDoc' });
document.getElementById('reveal').onclick = () => vs.postMessage({ type: 'reveal' });
// Zoom: 1 = the page fits the tab's width (up to 820 px). Buttons, Ctrl/Cmd +/-/0, Ctrl/Cmd + scroll or a trackpad pinch,
// and double-click a page (to 200% and back). The point under the cursor (or the middle) stays put while zooming.
const view = document.getElementById('view'), pct = document.getElementById('pct'), imgs = [...document.querySelectorAll('.pages img')];
const MIN = 0.5, MAX = 4, STEPS = [0.5, 0.67, 0.75, 0.9, 1, 1.25, 1.5, 2, 2.5, 3, 4];
let z = (vs.getState() || {}).z || 1;
const fitWidth = () => Math.min(820, Math.max(200, view.clientWidth - 32));
function apply(next, cx, cy) {
  next = Math.min(MAX, Math.max(MIN, next));
  const r = view.getBoundingClientRect(), px = cx ?? r.width / 2, py = cy ?? r.height / 2;
  const fx = (view.scrollLeft + px) / Math.max(1, view.scrollWidth), fy = (view.scrollTop + py) / Math.max(1, view.scrollHeight);
  z = next;
  for (const i of imgs) i.style.width = Math.round(fitWidth() * z) + 'px';
  view.scrollLeft = fx * view.scrollWidth - px; view.scrollTop = fy * view.scrollHeight - py;
  pct.textContent = z === 1 ? 'Fit' : Math.round(z * 100) + '%';
  vs.setState({ ...(vs.getState() || {}), z });
}
const step = dir => dir > 0 ? (STEPS.find(s => s > z + 1e-6) ?? MAX) : ([...STEPS].reverse().find(s => s < z - 1e-6) ?? MIN); // next stop up or down
document.getElementById('in').onclick = () => apply(step(1));
document.getElementById('out').onclick = () => apply(step(-1));
pct.onclick = () => apply(1);
view.addEventListener('wheel', ev => { // a trackpad pinch arrives as a wheel event with ctrlKey
  if (!ev.ctrlKey && !ev.metaKey) return;
  ev.preventDefault();
  const r = view.getBoundingClientRect();
  apply(z * Math.exp(-Math.max(-30, Math.min(30, ev.deltaY)) * 0.01), ev.clientX - r.left, ev.clientY - r.top); // capped: a wheel notch is ~1.35x
}, { passive: false });
view.addEventListener('dblclick', ev => { const r = view.getBoundingClientRect(); apply(z < 1.9 ? 2 : 1, ev.clientX - r.left, ev.clientY - r.top); });
window.addEventListener('keydown', ev => {
  if (!(ev.ctrlKey || ev.metaKey)) return;
  if (ev.key === '=' || ev.key === '+') { ev.preventDefault(); apply(step(1)); }
  else if (ev.key === '-') { ev.preventDefault(); apply(step(-1)); }
  else if (ev.key === '0') { ev.preventDefault(); apply(1); }
});
window.addEventListener('resize', () => apply(z));
apply(z);
</script></body></html>`;
}

function sheetHtml(name, s, nonce) {
  const e = x => String(x).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src https://docs.google.com https://*.google.com https://*.googleusercontent.com; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';">
<style>html,body{margin:0;height:100%;background:var(--vscode-editor-background);color:var(--vscode-foreground);font:13px var(--vscode-font-family)}
.bar{display:flex;align-items:center;gap:8px;height:36px;padding:0 12px;border-bottom:1px solid var(--vscode-panel-border)}
.bar b{font-weight:600}.bar span{opacity:.65}.sp{flex:1}
.bar .live{opacity:1;display:inline-flex;align-items:center;gap:5px;font-size:11px;font-weight:600;color:var(--vscode-testing-iconPassed,#3fb950)}
.bar .live i{width:6px;height:6px;border-radius:50%;background:currentColor}
button:disabled{opacity:.6;cursor:default}
button{display:inline-flex;align-items:center;gap:6px;background:var(--vscode-button-secondaryBackground);color:var(--vscode-button-secondaryForeground);border:0;border-radius:4px;padding:4px 10px;font:inherit;cursor:pointer}
button:hover{background:var(--vscode-button-secondaryHoverBackground)}
iframe{display:block;border:0;width:100%;height:calc(100% - 37px);background:#fff}</style></head><body>
<div class="bar"><b>${e(name)} tracker</b><span class="live"><i></i>Live</span><span>Updates as the sheet changes</span><div class="sp"></div>
<button id="reload"><svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M13 8a5 5 0 1 1-1.5-3.5M13 2.5V5h-2.5"/></svg>Refresh</button>
<button id="open"><svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M9 3h4v4M13 3L7.5 8.5"/><path d="M11.5 9.5v3.5h-8.5v-8.5h3.5"/></svg>Open in Google Sheets</button></div>
<iframe id="f" src="${e(s.preview)}" title="${e(name)} tracker"></iframe>
<script nonce="${nonce}">const vs=acquireVsCodeApi();
document.getElementById('open').onclick=()=>vs.postMessage({type:'openSheetExternal'});
// Refresh: a brand-new frame at a never-seen URL, so nothing is served from a cache and the sheet loads fresh.
const base=${JSON.stringify(s.preview)};
document.getElementById('reload').onclick=()=>{const b=document.getElementById('reload'),old=document.getElementById('f'),f=old.cloneNode(false);
  b.disabled=true;f.src=base+'&_='+Date.now();f.onload=()=>{b.disabled=false;};old.replaceWith(f);setTimeout(()=>{b.disabled=false;},8000);};</script></body></html>`;
}

function normalize(c) {
  if (typeof c === 'string') return [{ t: 'text', v: c }];
  return (c || []).map(x => x.type === 'image'
    ? { t: 'image', v: `data:${x.source?.media_type || 'image/png'};base64,${x.source?.data}` }
    : { t: 'text', v: x.text || '' });
}

let hub;
// A newer Kestrel installed next to this one only takes over after a window reload; say so with a one-click button.
function watchForUpdates(context) {
  const dir = path.dirname(context.extensionPath), mine = VERSION;
  const newer = v => { const a = v.split('.').map(Number), b = mine.split('.').map(Number); for (let i = 0; i < 3; i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0); return false; };
  let shown = false;
  const check = () => {
    if (shown) return;
    let found = '';
    try { for (const f of fs.readdirSync(dir)) { const m = f.match(/^kestrel\.kestrel-vscode-(\d+\.\d+\.\d+)$/); if (m && newer(m[1]) && fs.existsSync(path.join(dir, f, 'package.json'))) found = m[1]; } } catch { return; }
    if (!found) return;
    // Reload by itself once nothing is mid-task (a reload would cut off a working chat), at most once per version, so a version
    // VS Code won't load can't loop the window; otherwise, or with kestrel.autoReload off, ask.
    const auto = cfg().get('autoReload') !== false && context.globalState.get('kestrel.autoReloadedFor') !== found;
    if (auto) {
      if (hub && [...hub.chats.values()].some(c => c.running)) return; // try again in 5 seconds
      shown = true;
      context.globalState.update('kestrel.autoReloadedFor', found).then(() => vscode.commands.executeCommand('workbench.action.reloadWindow'));
      return;
    }
    shown = true;
    vscode.window.showInformationMessage(`Kestrel ${found} is installed. Reload the window to use it.`, 'Reload').then(c => { if (c === 'Reload') vscode.commands.executeCommand('workbench.action.reloadWindow'); else shown = false; });
  };
  const t = setInterval(check, 5000);
  context.subscriptions.push({ dispose: () => clearInterval(t) });
}

function activate(context) {
  watchForUpdates(context);
  hub = new Hub(context);
  hub.fleet.start();
  context.subscriptions.push({ dispose: () => hub.fleet.stop() });
  const recentOrNew = () => { const m = hub.store.list()[0]; return (m && hub.getChat(m.id)) || hub.newChat(); };
  context.subscriptions.push(
    vscode.window.registerUriHandler({ handleUri: () => vscode.commands.executeCommand('kestrel.open') }),
    vscode.window.registerWebviewViewProvider('kestrel.chat', {
      resolveWebviewView(view) {
        view.webview.options = hub.webviewOptions();
        view.webview.html = hub.html(view.webview);
        const b = new Binding(hub, view.webview, null);
        hub.bindings.add(b);
        b.bind(hub.newChat());
        view.onDidDispose(() => b.dispose());
      },
    }, { webviewOptions: { retainContextWhenHidden: true } }),
    // Tabs come back after a VS Code restart, each on the chat it was showing.
    vscode.window.registerWebviewPanelSerializer('kestrel.panel', {
      async deserializeWebviewPanel(panel, state) {
        hub.adoptPanel(panel, (state?.chatId && hub.getChat(state.chatId)) || hub.newChat());
      },
    }),
    vscode.commands.registerCommand('kestrel.open', () => {
      if (hub.lastPanel) return hub.lastPanel.reveal();
      hub.openPanel(hub.newChat());
    }),
    vscode.commands.registerCommand('kestrel.newTab', () => hub.openPanel(hub.newChat())),
    vscode.commands.registerCommand('kestrel.newChat', () => { const b = hub.activeBinding(); b ? b.bind(hub.newChat()) : hub.openPanel(hub.newChat()); }),
    vscode.commands.registerCommand('kestrel.resume', () => hub.openPanel(recentOrNew())),
    vscode.commands.registerCommand('kestrel.history', async () => {
      const items = hub.store.list().map(m => ({ label: (hub.chats.get(m.id)?.running ? '$(loading~spin) ' : '') + m.title, description: new Date(m.updated).toLocaleString(), id: m.id }));
      if (!items.length) return vscode.window.showInformationMessage('No Kestrel chats yet.');
      const pick = await vscode.window.showQuickPick(items, { placeHolder: 'Open a Kestrel chat', matchOnDescription: true });
      if (!pick) return;
      const chat = hub.getChat(pick.id);
      const b = hub.activeBinding();
      b ? (b.bind(chat), b.panel?.reveal()) : hub.openPanel(chat);
    }),
    vscode.commands.registerCommand('kestrel.stop', () => hub.activeBinding()?.chat?.stop()),
    vscode.commands.registerCommand('kestrel.stopAgents', async () => {
      const n = await hub.fleet.stopAgents();
      vscode.window.showInformationMessage(n ? `Asked ${n} running profile${n === 1 ? '' : 's'} to stop their agent (the browsers stay open).` : 'No Kestrel browsers are running.');
    }),
  );
}

function deactivate() {
  if (!hub) return;
  for (const c of hub.chats.values()) { c.stop(); hub.store.save(c, true); }
}
module.exports = { activate, deactivate, Hub, Chat, Store, Binding, Fleet, documentHtml };
