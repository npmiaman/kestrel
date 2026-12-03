(function () {
  const vscode = acquireVsCodeApi();
  const $ = (h) => { const t = document.createElement('template'); t.innerHTML = h.trim(); return t.content.firstChild; };
  const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  // Panel icons: SVG only, never emoji. Line icons inherit the text colour.
  const GL = {
    linkedin: '<rect x="2.5" y="2.5" width="11" height="11" rx="2"/><path d="M5.5 7.2V11M5.5 5.2v.1M8 11V7.2M8 9c0-1.1.8-1.8 1.8-1.8s1.7.7 1.7 1.8v2"/>',
    pencil: '<path d="M3 13l.9-3.4 6.6-6.6 2.5 2.5-6.6 6.6z"/><path d="M9.3 4.2l2.5 2.5"/>',
    user: '<circle cx="8" cy="5.5" r="2.5"/><path d="M3 13.5c.8-2.6 2.7-4 5-4s4.2 1.4 5 4"/>',
    upload: '<path d="M8 10.5V2.5M4.5 6L8 2.5 11.5 6"/><path d="M2.5 10v3.5h11V10"/>',
    image: '<rect x="2.5" y="3" width="11" height="10" rx="1.2"/><circle cx="6" cy="6.5" r="1.2"/><path d="M13.5 10.5l-3-3-5.5 5.5"/>',
    file: '<path d="M4 2.5h5.5L12 5v8.5H4z"/><path d="M9.5 2.5V5H12"/>',
    safe: '<path d="M8 2l5 2v4c0 3-2.2 5.2-5 6-2.8-.8-5-3-5-6V4z"/><path d="M5.8 8l1.6 1.6L10.4 6.6"/>',
    trash: '<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.7 8.5h5.6l.7-8.5"/>',
    list: '<path d="M5.5 4.5h8M5.5 8h8M5.5 11.5h8M2.5 4.5h.5M2.5 8h.5M2.5 11.5h.5"/>',
    agreement: '<path d="M4 2.5h5.5L12 5v8.5H4z"/><path d="M9.5 2.5V5H12M6 8h4M6 10.5h2.5"/>',
    folder: '<path d="M2 4.5h4l1.2 1.5H14v7H2z"/>',
    snippet: '<path d="M5.5 4.5L2.5 8l3 3.5M10.5 4.5l3 3.5-3 3.5"/>',
    briefcase: '<rect x="2" y="5" width="12" height="8" rx="1"/><path d="M5.5 5V3.5h5V5M2 8.5h12"/>',
    spark: '<path d="M8 2v12M2.8 5l10.4 6M2.8 11l10.4-6"/>',
    dot: '<circle cx="8" cy="8" r="3" fill="currentColor" stroke="none"/>',
    globe: '<circle cx="8" cy="8" r="5.5"/><path d="M2.5 8h11M8 2.5c-2 2-2 9 0 11M8 2.5c2 2 2 9 0 11"/>',
    check: '<path d="M3.5 8.5l3 3 6-7"/>',
    up: '<path d="M8 13V3M3.5 7.5L8 3l4.5 4.5"/>',
    stop: '<rect x="4" y="4" width="8" height="8" rx="1.2" fill="currentColor" stroke="none"/>',
    x: '<path d="M4 4l8 8M12 4l-8 8"/>',
    caret: '<path d="M4.5 6.5L8 10l3.5-3.5"/>',
    mail: '<rect x="2" y="3.5" width="12" height="9" rx="1"/><path d="M2.5 4.5L8 9l5.5-4.5"/>',
    reply: '<path d="M6.5 4L3 7.5 6.5 11"/><path d="M3 7.5h6.5A3.5 3.5 0 0 1 13 11v1.5"/>',
    chat: '<path d="M2.5 3.5h11v7.5H7l-3 2.5v-2.5H2.5z"/>',
    target: '<circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2.5"/>',
    pulse: '<path d="M1.5 8h3l1.5-4 3 8 1.5-4h4"/>',
    home: '<path d="M2.5 7.5L8 3l5.5 4.5"/><path d="M4 6.5V13h3v-3.5h2V13h3V6.5"/>',
    k: '<path fill="currentColor" stroke="none" shape-rendering="crispEdges" d="M3 1h2v14H3zM5 7h2v2H5zM7 5h2v2H7zM7 9h2v2H7zM9 3h2v2H9zM9 11h2v2H9zM11 1h2v2h-2zM11 13h2v2h-2z"/>',
    play: '<path d="M5 3.5l7.5 4.5L5 12.5z"/>',
    plus: '<path d="M8 3v10M3 8h10"/>',
    warn: '<path d="M8 2.5l6 10.5H2z"/><path d="M8 6.5v3M8 11.3v.2"/>',
    ext: '<path d="M9 3h4v4M13 3L7.5 8.5"/><path d="M11.5 9.5v3.5h-8.5v-8.5h3.5"/>',
    chev: '<path d="M6 4l4 4-4 4"/>',
    sheet: '<rect x="2.5" y="2.5" width="11" height="11" rx="1"/><path d="M2.5 6h11M2.5 9.5h11M6.5 6v7.5"/>',
    repeat: '<path d="M3 7a5 5 0 0 1 8.5-3.5L13 5M13 2.5V5h-2.5M13 9a5 5 0 0 1-8.5 3.5L3 11M3 13.5V11h2.5"/>',
  };
  const gl = (k, n = 13) => `<svg class="gl" viewBox="0 0 16 16" width="${n}" height="${n}" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${GL[k]}</svg>`;


  const BASE = document.currentScript.src;
  const MASCOT = Object.fromEntries(['idle', 'working', 'reading', 'happy', 'delivering', 'tired', 'done', 'alarmed'].map(k => [k, `mascot-${k}.svg`])); // the pixel K, one per state
  const mascotUrl = k => new URL(MASCOT[k] || MASCOT.idle, BASE).href;
  const kestrelImg = (h, id) => `<img ${id ? `id="${id}" ` : ''}src="${mascotUrl('idle')}" height="${h}" alt="Kestrel" style="height:${h}px;width:auto">`;
  let mascotTimer = null, mascotState = 'idle';
  function mascot(state, resetMs) {
    mascotState = state; clearTimeout(mascotTimer);
    document.querySelectorAll('img[data-mascot],#hmas').forEach(i => { i.src = mascotUrl(state); });
    if (resetMs) mascotTimer = setTimeout(() => mascot(running ? 'working' : 'idle'), resetMs);
  }

  const PLUS_SVG = '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>';
  const SLASH_SVG = '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"><rect x="2.5" y="2.5" width="11" height="11" rx="2"/><path d="M9.6 5L6.4 11"/></svg>';
  const app = document.getElementById('app');
  app.innerHTML = `
    <header><button class="vt" id="view"></button><span class="ctitle untitled" id="ctitle" title="Click to rename">Untitled</span><span class="ctitle" id="dtitle" hidden>Dashboard</span><span class="sp"></span>
      <button class="chip btn" id="live" hidden title="What every session is doing right now, and what the team just did"></button>
      <span class="chip" id="fleet" hidden></span>
      <span class="chip bad" id="conn" hidden></span>
      <button class="ib" id="hist" title="Chat history"><svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.3"><circle cx="8" cy="8" r="6"/><path d="M8 4.5V8l2.5 1.5"/></svg></button>
      <button class="ib" id="new" title="New chat (opens a new tab)"><svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M8 3v10M3 8h10"/></svg></button></header>
    <div id="livePanel" hidden role="region" aria-label="Live team activity"></div>
    <div id="histPanel" hidden><input id="histQ" placeholder="Search chats…"><div id="histList"></div></div>
    <div id="stale" hidden>Kestrel was updated. Reload the window to finish. <button>Reload window</button></div>
    <div id="dash" hidden role="region" aria-label="Dashboard"></div>
    <div id="modal" hidden><div class="mbox" role="dialog" aria-modal="true" aria-labelledby="mtitle">
      <div class="mhd"><span id="mtitle"></span><button class="ib" data-m="close" aria-label="Close">${gl('x', 13)}</button></div>
      <p class="mp" id="mdesc"></p>
      <textarea id="mproxies" rows="7" spellcheck="false" placeholder="Paste your proxies here, one per line" aria-label="Proxies, one per line"></textarea>
      <div class="mrow"><label>Name<input id="mname" maxlength="70"></label><span class="mprev" id="mprev"></span></div>
      <div id="merr" class="merr" role="alert" hidden></div>
      <div class="mfoot"><span id="mcount" class="dmut"></span><span class="sp"></span><button class="db" data-m="close">Cancel</button><button class="db pri" id="mgo">Add</button></div>
    </div></div>
    <div id="log"></div>
    <footer><div id="queue" hidden role="region" aria-label="Queued messages"></div><div class="box"><div id="atts"></div><textarea id="in" rows="1" placeholder="Ask Kestrel… @ for files and folders, @browser: to browse the web"></textarea>
      <div class="bar">
        <button class="ib" id="plus" title="Attach files, add context, browse the web">${PLUS_SVG}</button>
        <button class="ib" id="slash" title="Commands (type /)">${SLASH_SVG}</button>
        <button class="model" id="client" title="Which client this chat works for" hidden></button>
        <button class="model" id="model" title="Switch model"></button><span class="sp"></span>
        <button class="mode" id="send"><span class="mi"></span><span class="ml"></span></button>
        <button class="go" id="go" title="Send">${gl('up', 14)}</button></div></div>
    <div id="modeMenu" hidden></div>
    <div id="atMenu" class="pop at" hidden></div><div id="plusMenu" class="pop" hidden></div><div id="slashMenu" class="pop" hidden></div><div id="modelMenu" class="pop" hidden></div><div id="clientMenu" class="pop" hidden></div></footer>
    <div id="viewer" hidden role="dialog" aria-modal="true" aria-label="Image viewer"><div class="vbox"><div class="vhd"><span class="vt"></span><button class="ib" data-vclose aria-label="Close">${gl('x', 13)}</button></div></div></div>
    <div id="dropzone" hidden><div class="dzin">${gl('upload', 22)}<b>Drop to attach</b><span>Images, PDFs, Word, Excel, PowerPoint, text, any file</span></div></div>`;
  const log = document.getElementById('log'), input = document.getElementById('in'), go = document.getElementById('go');
  let lastFailed = false, running = false, cur = null, working = null, cards = {}, hidden = {};

  // --- tool presentation -------------------------------------------------------------------------------------------
  // every tool's icon, title and LIVE rule come from tools.js (also what the node tests and the server-drift test read)
  const { present, arg: catalogArg, isLive } = window.KestrelTools;
  const pretty = n => n.replace(/^mcp__kestrel__/, '').replace(/_/g, ' ');
  function fmtInput(i) { try { return JSON.stringify(i, null, 2); } catch { return String(i); } }
  // Claude Code style: a short argument next to the tool name, and the real input (not JSON) in the IN block.
  const base = f => String(f || '').split('/').pop();
  function toolArg(name, i = {}) {
    if (name === 'Read') return base(i.file_path);
    if (name === 'Bash') return i.description || String(i.command || '').split('\n')[0];
    if (name === 'WebSearch') return i.query || '';
    if (name === 'WebFetch') { try { return new URL(i.url).host; } catch { return i.url || ''; } }
    if (name === 'Glob' || name === 'Grep') return i.pattern || '';
    return catalogArg(name, i);
  }
  function toolIn(name, i = {}) {
    if (name === 'Bash') return i.command || '';
    if (name === 'Read') return i.file_path || '';
    if (name === 'WebSearch') return i.query || '';
    if (name === 'WebFetch') return i.url || '';
    return Object.keys(i).length ? fmtInput(i) : '';
  }

  // --- tiny markdown -----------------------------------------------------------------------------------------------
  // Decision options: Claude ends a message with <options question="…">- label | detail</options>; we render buttons.
  const OPT_RE = /<options(?:\s+question="([^"]*)")?\s*>([\s\S]*?)<\/options>/i;
  function splitOptions(src) {
    const m = src.match(OPT_RE);
    if (!m) return { body: src.replace(/<options[\s\S]*$/i, '').trimEnd(), opts: null }; // hide a half-streamed block
    const items = m[2].split('\n').map(l => l.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim()).filter(Boolean).map(l => {
      const [label, ...rest] = l.split(/\s+[|—–]\s+|\s+-\s+/);
      return { label: label.replace(/\*\*/g, '').trim(), detail: rest.join(' — ').trim() };
    }).filter(o => o.label).slice(0, 6);
    return { body: src.replace(OPT_RE, '').trimEnd(), opts: items.length ? { q: (m[1] || '').trim(), items } : null };
  }
  let openOpts = null; // the latest unanswered options card
  function renderOptions(o) {
    const el = $(`<div class="opts tline">${o.q ? `<div class="oq">${esc(o.q)}</div>` : ''}
      ${o.items.map((it, i) => `<button class="oi" data-label="${esc(it.label)}"><span class="on">${i + 1}</span><span class="ot"><b>${esc(it.label)}</b>${it.detail ? `<small>${esc(it.detail)}</small>` : ''}</span></button>`).join('')}
      <div class="oi other" role="button" tabindex="0"><span class="on">${o.items.length + 1}</span><span class="ot"><b>Something else…</b><small>Type your own answer</small>
        <input class="oin" type="text" placeholder="Type your answer, then Enter" hidden></span></div></div>`);
    el._q = o.q;
    const other = el.querySelector('.other'), oin = other.querySelector('.oin');
    const closeOther = () => { other.classList.remove('editing'); oin.hidden = true; oin.value = ''; };
    other._open = () => { other.classList.add('editing'); oin.hidden = false; oin.focus(); };
    el.addEventListener('click', e => {
      if (el.classList.contains('done') || running || e.target === oin) return;
      const b = e.target.closest('.oi'); if (!b) return;
      if (b === other) { other._open(); return; }
      vscode.postMessage({ type: 'send', text: b.dataset.label, attachments: [], web: false });
    });
    oin.addEventListener('keydown', e => {
      e.stopPropagation(); // keep digits and Enter out of the global shortcuts
      if (e.key === 'Escape') { e.preventDefault(); closeOther(); input.focus(); }
      else if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        const t = oin.value.trim(); if (!t || running) return;
        vscode.postMessage({ type: 'send', text: t, attachments: [], web: false });
      }
    });
    return el;
  }
  function settleOptions(answer) {
    if (!openOpts) return;
    const el = openOpts; openOpts = null;
    // Fold the answered card into one line: the question and what was chosen.
    const label = [...el.querySelectorAll('.oi[data-label]')].find(b => b.dataset.label === answer)?.dataset.label || answer;
    const CHECK = '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 8.5l3 3 6-7"/></svg>';
    el.className = 'opts tline answered';
    el.innerHTML = `${el._q ? `<span class="aq">${esc(el._q)}</span>` : '<span class="aq">You chose</span>'}<span class="aa">${CHECK}${esc(label || 'Answered')}</span>`;
  }


  // Markdown subset: fenced code, paragraphs, - and 1. lists, headings, rules, **bold**, *italic*, `code`, r/ and u/ mentions.
  function md(src) {
    const inl = t => esc(t).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
      .replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s).,;:!?]|$)/g, '$1<i>$2</i>');
    function block(text) {
      const out = []; let para = [], list = null, kind = '';
      const flushP = () => { if (para.length) { out.push(`<p>${para.map(inl).join('<br>')}</p>`); para = []; } };
      const flushL = () => { if (list) { out.push(`<${kind}>${list.map(x => `<li>${inl(x)}</li>`).join('')}</${kind}>`); list = null; } };
      for (const line of text.split('\n')) {
        let m;
        if (!line.trim()) { flushP(); flushL(); }
        else if ((m = line.match(/^\s*[-*•] +(.*)/))) { flushP(); if (kind !== 'ul') flushL(); kind = 'ul'; (list = list || []).push(m[1]); }
        else if ((m = line.match(/^\s*\d+[.)] +(.*)/))) { flushP(); if (kind !== 'ol') flushL(); kind = 'ol'; (list = list || []).push(m[1]); }
        else if ((m = line.match(/^#{1,6} +(.*)/))) { flushP(); flushL(); out.push(`<h4>${inl(m[1])}</h4>`); }
        else if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { flushP(); flushL(); out.push('<hr>'); }
        else if (list && /^\s{2,}\S/.test(line)) list[list.length - 1] += ' ' + line.trim(); // wrapped list item
        else { flushL(); para.push(line); }
      }
      flushP(); flushL();
      return out.join('');
    }
    return src.split(/```(?:[\w-]*)\n?([\s\S]*?)(?:```|$)/g)
      .map((p, i) => i % 2 ? `<pre><code>${esc(p.replace(/\n$/, ''))}</code></pre>` : block(p)).join('');
  }

  // --- rendering ---------------------------------------------------------------------------------------------------
  // Follow new output only while the reader is at the bottom. Any upward scroll (wheel, trackpad, keys, scrollbar)
  // releases it; scrolling back to the bottom re-attaches. Sending a message re-attaches too.
  let stick = true, lastTop = 0;
  const scroll = () => { log.scrollTop = log.scrollHeight; lastTop = log.scrollTop; };
  const nearBottom = () => stick;
  log.addEventListener('wheel', e => { if (e.deltaY < 0) stick = false; }, { passive: true });
  log.addEventListener('scroll', () => {
    const gap = log.scrollHeight - log.scrollTop - log.clientHeight;
    if (log.scrollTop < lastTop - 1) stick = false;
    if (gap < 6) stick = true;
    lastTop = log.scrollTop;
  });
  // Each user message starts a turn; everything until the next message goes inside it, so the message can stay
  // pinned to the top while you read its reply (like Claude Code) and hand over to the next one.
  let turn = null, grp = null;
  // Consecutive thinking + tool calls collapse into one activity row ("Read 4 files, ran 7 commands, thought 14s").
  // The active group stays open so the work is visible live; it folds up as soon as the reply starts.
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
  function inGroup(el) {
    if (!grp) {
      grp = add($('<details class="acts tline" open><summary><span class="as"></span><span class="chev">›</span></summary><div class="al"></div></details>'));
    }
    grp.querySelector('.al').appendChild(el);
    updGroup(grp);
    if (nearBottom()) scroll();
    return el;
  }
  function updGroup(g) {
    if (!g) return;
    let ms = 0, read = 0, bash = 0, web = 0, pig = 0, other = 0, failed = 0;
    for (const it of g.querySelector('.al').children) {
      if (it.classList.contains('thought')) ms += it._ms || 0;
      else if (it._tool) {
        const n = it._tool;
        if (n === 'Read') read++; else if (n === 'Bash') bash++; else if (n === 'WebSearch' || n === 'WebFetch') web++;
        else if (n.startsWith('mcp__kestrel__')) pig++; else other++;
        if (it.classList.contains('error')) failed++;
      }
    }
    const parts = [];
    if (pig) parts.push(plural(pig, 'Kestrel step'));
    if (read) parts.push(`read ${plural(read, 'file')}`);
    if (bash) parts.push(`ran ${plural(bash, 'command')}`);
    if (web) parts.push(`searched the web${web > 1 ? ` ${web}×` : ''}`);
    if (other) parts.push(`used ${plural(other, 'tool')}`);
    if (ms) parts.push(parts.length ? `thought ${fmtDur(ms)}` : `Thought for ${fmtDur(ms)}`);
    let t = parts.join(', ') || 'Working';
    t = t.charAt(0).toUpperCase() + t.slice(1);
    g.querySelector('.as').innerHTML = esc(t) + (failed ? ` <span class="afail">· ${failed} failed</span>` : '');
    g.classList.toggle('failed', !!failed);
  }
  function closeGroup() { if (grp) { grp.open = false; grp = null; } }
  function add(el) {
    const nb = nearBottom(), parent = turn || log;
    if (working && el !== working && working.parentNode === parent) parent.insertBefore(el, working); else parent.appendChild(el);
    if (nb) scroll(); return el;
  }
  function clearEmpty() { log.querySelector('.empty')?.remove(); }
  function showEmpty() {
    const sug = ['What\'s hot in r/webdev right now?', 'Check the status of my browser profile', 'Read this thread and draft a reply: <url>'];
    const e = add($(`<div class="empty"><div class="big"><span class="pg bob">${kestrelImg(88)}</span></div><h1 class="hero">Kestrel</h1><div class="sug">${sug.map(s => `<button>${esc(s)}</button>`).join('')}</div></div>`));
    e.querySelectorAll('button').forEach((b, i) => b.onclick = () => { input.value = sug[i]; input.focus(); });
  }
  // Claude Code-style spinner: cycling glyph, rotating verb, elapsed time for the whole turn.
  const VERBS = ['Thinking', 'Cogitating', 'Combobulating', 'Pondering', 'Ruminating', 'Percolating', 'Noodling', 'Mulling',
    'Brewing', 'Conjuring', 'Musing', 'Wrangling', 'Schlepping', 'Discombobulating', 'Contemplating', 'Deliberating',
    'Simmering', 'Marinating', 'Puzzling', 'Spelunking', 'Cooing', 'Pecking', 'Fluttering', 'Homing', 'Flapping', 'Strutting'];
  let turnStart = Date.now(), spinTimer = null, verbTimer = null, verb = 'Thinking', turnTokens = 0, thinkingNow = false, curThink = null, lastThought = null;
  const PAST = ['Brewed', 'Cooked', 'Baked', 'Churned', 'Crunched', 'Simmered', 'Marinated', 'Noodled', 'Pondered', 'Flew'];
  const fmtTok = n => n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, '') + 'k' : String(n);
  const fmtDur = ms => { const t = Math.max(1, Math.round(ms / 1000)); return t < 60 ? `${t}s` : `${Math.floor(t / 60)}m ${t % 60}s`; };
  const pickVerb = () => { let v; do { v = VERBS[Math.floor(Math.random() * VERBS.length)]; } while (v === verb); verb = v; };
  function paintSpinner() {
    if (!working) return;
    const secs = Math.floor((Date.now() - turnStart) / 1000);
    working.querySelector('.v').textContent = verb + '…';
    working.querySelector('.t').textContent = `(${fmtDur(Date.now() - turnStart)}${turnTokens ? ` · ↓ ${fmtTok(turnTokens)} tokens` : ''}${thinkingNow ? ' · thinking' : ''} · esc to interrupt)`;
  }
  function setWorking(on) {
    if (on && working) return;
    clearInterval(spinTimer); clearInterval(verbTimer); spinTimer = verbTimer = null;
    working?.remove(); working = null;
    if (!on) return;
    working = $(`<div class="working tline"><span class="g spin">${gl('spark')}</span><span class="v"></span><span class="t"></span></div>`);
    add(working);
    spinTimer = setInterval(paintSpinner, 500);
    verbTimer = setInterval(() => { pickVerb(); paintSpinner(); }, 3500);
    paintSpinner();
  }
  function endBot() { cur = null; }

  // Click the chat name to rename it (Enter saves, Esc cancels).
  function startRename() {
    const el = document.getElementById('ctitle');
    if (el.querySelector('input')) return;
    const old = el.classList.contains('untitled') ? '' : el.textContent;
    const inp = document.createElement('input');
    inp.className = 'ctin'; inp.value = old; inp.placeholder = 'Name this chat';
    el.textContent = ''; el.appendChild(inp); inp.focus(); inp.select();
    let done = false;
    const finish = save => {
      if (done) return; done = true;
      const t = inp.value.replace(/\s+/g, ' ').trim();
      setTitle(save && t ? t : old);
      if (save && t && t !== old) vscode.postMessage({ type: 'rename', title: t });
    };
    inp.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); finish(true); } else if (e.key === 'Escape') { e.preventDefault(); finish(false); } });
    inp.addEventListener('blur', () => finish(true));
  }
  function setTitle(t) { const el = document.getElementById('ctitle'); el.textContent = t || 'Untitled'; el.title = 'Click to rename'; el.classList.toggle('untitled', !t); }
  // Attachment chips: click an image to see it in a floating viewer (Esc, the X or a click outside closes it); click any other
  // file to open it in VS Code. Chips from before attachments kept their path aren't clickable.
  const IMG_EXT = /\.(png|jpe?g|gif|webp|svg|bmp|heic|heif|tiff?)$/i;
  const isImage = a => IMG_EXT.test(a.label || '') || IMG_EXT.test(a.path || '');
  const openable = a => (a.kind === 'file' || a.kind === 'folder') && !!a.path;
  const openAttrs = a => openable(a) ? ` role="button" tabindex="0" data-open="${esc(a.path)}" data-read="${esc(a.read || '')}" data-label="${esc(a.label)}" title="${isImage(a) ? 'View image' : 'Open in VS Code'}"` : '';
  function openChip(el) { vscode.postMessage({ type: 'openAttachment', path: el.dataset.open, read: el.dataset.read || undefined, label: el.dataset.label }); }
  document.addEventListener('click', e => { const c = e.target.closest('[data-open]'); if (c && !e.target.closest('[data-rm]')) openChip(c); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !viewer.hidden) { closeViewer(); e.stopPropagation(); return; }
    const c = e.target.closest && e.target.closest('[data-open]'); if (c && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); openChip(c); }
  }, true);
  const viewer = document.getElementById('viewer');
  function closeViewer() { viewer.hidden = true; const img = viewer.querySelector('img'); if (img) img.remove(); } // no empty <img> left behind
  viewer.addEventListener('click', e => { if (e.target === viewer || e.target.closest('[data-vclose]')) closeViewer(); });

  const handlers = {
    imageView(m) {
      viewer.querySelector('.vt').textContent = m.label || '';
      const old = viewer.querySelector('img'); if (old) old.remove();
      const img = document.createElement('img'); img.src = m.src; img.alt = m.label || 'Attached image'; viewer.querySelector('.vbox').appendChild(img);
      viewer.hidden = false; viewer.querySelector('[data-vclose]').focus();
    },
    title(m) { setTitle(m.title); },
    chatInfo(m) { setTitle(m.title); liveModel = ''; chatId = m.id; vscode.setState({ ...(vscode.getState() || {}), chatId: m.id }); document.getElementById('conn').hidden = true; closeHist(); },
    history(m) { histItems = m.items; chatId = m.current || chatId; if (!histPanel.hidden) renderHist(); if (!dash.hidden && dashData) renderDash(); },
    reset() { setWorking(false); turn = null; grp = null; openOpts = null; log.innerHTML = ''; cards = {}; cur = null; showEmpty(); },
    state(m) {
      running = m.running; renderGo(); if (running) mascot('working');
      stale.hidden = m.v === UI_VERSION;
      ui = { mode: MODE_INFO[m.mode] ? m.mode : (m.allowSend ? 'sends' : 'drafts'), model: m.model || '' }; renderMode();
      if (!running) setWorking(false);
    },
    user(m) { settleOptions(m.text); clearEmpty(); endBot(); stick = true; if (document.getElementById('ctitle').classList.contains('untitled')) setTitle((m.text || '').replace(/\s+/g, ' ').slice(0, 80));
      const chips = (m.attachments || []).map(a => `<span class="att${openable(a) ? ' open' : ''}"${openAttrs(a)}>${gl(a.kind === 'file' ? (isImage(a) ? 'image' : 'file') : a.kind === 'folder' ? 'folder' : 'snippet')} ${esc(a.label)}</span>`).join('') + (m.web ? `<span class="att">${gl('globe')} web</span>` : '');
      setWorking(false); grp = null;
      turn = $('<div class="turn"></div>'); log.appendChild(turn);
      add($(`<div class="uhead"><div class="msg user">${esc(m.text)}${chips ? `<div class="uatts">${chips}</div>` : ''}</div></div>`)); turnStart = Date.now(); verb = 'Thinking'; turnTokens = 0; thinkingNow = false; setWorking(true); },
    init(m) {
      liveModel = m.model || liveModel; renderMode();
      const c = document.getElementById('conn'); // only shown when something is wrong
      c.hidden = m.kestrel === 'connected';
      if (!c.hidden) { c.textContent = 'kestrel: ' + m.kestrel; c.title = 'The Kestrel MCP server did not start. Is the Kestrel app running (`kestrel app --no-window`) and the kestrel.command setting right?'; }
    },
    fleet(m) { // the Kestrel app, seen from the extension host: up/down, signed in, browsers running, any running profile with no proxy
      const c = document.getElementById('fleet');
      c.onclick = null;
      if (!m.up) { c.hidden = false; c.className = 'chip bad'; c.textContent = 'Starting Kestrel app…'; c.title = 'The Kestrel app is not answering on 127.0.0.1. The extension starts it (`kestrel app --no-window`); if this stays, check the kestrel.command setting.'; return; }
      if (m.signin) { c.hidden = false; c.className = 'chip bad btn'; c.textContent = 'Sign in to Kestrel'; c.title = 'The Kestrel app is running but nobody is signed in. Click to open it and sign in or create the first account.'; c.onclick = () => vscode.postMessage({ type: 'openApp' }); return; }
      c.hidden = !m.running;
      c.className = 'chip ' + (m.noProxy ? 'bad' : 'ok');
      c.textContent = m.running + (m.running === 1 ? ' browser' : ' browsers') + (m.noProxy ? ` · ${m.noProxy} no proxy` : '');
      c.title = m.noProxy ? 'A running profile has no proxy: Reddit sees your own IP. Ask Kestrel to check the proxy.' : 'Kestrel browsers running now';
    },
    blockStart() { thinkingNow = false; closeGroup(); cur = add($('<div class="msg bot tline"></div>')); cur._raw = ''; },
    delta(m) { if (!cur) handlers.blockStart(); cur._raw += m.text; cur.innerHTML = md(splitOptions(cur._raw).body); if (nearBottom()) scroll(); },
    text(m) {
      closeGroup(); if (!cur) cur = add($('<div class="msg bot tline"></div>'));
      const { body, opts } = splitOptions(m.text);
      cur.innerHTML = md(body); if (!body.trim()) cur.remove();
      endBot();
      if (opts) { settleOptions(); openOpts = add(renderOptions(opts)); }
    },
    thinkStart() {
      endBot(); thinkingNow = true; verb = 'Thinking'; paintSpinner();
      curThink = inGroup($(`<details class="thought tline" open><summary><span class="tg">${gl('spark', 12)}</span><span class="tl">Thinking…</span></summary><div class="tb"></div></details>`));
      curThink._raw = '';
    },
    thinkDelta(m) {
      if (!curThink) handlers.thinkStart();
      curThink._raw += m.text; curThink.querySelector('.tb').textContent = curThink._raw.trim();
      if (nearBottom()) scroll();
    },
    thought(m) {
      const el = curThink || inGroup($(`<details class="thought tline"><summary><span class="tg">${gl('spark', 12)}</span><span class="tl"></span></summary><div class="tb"></div></details>`));
      const txt = (m.text || el._raw || '').trim();
      el.querySelector('.tb').textContent = txt;
      if (!txt) el.classList.add('empty-thought');
      el._label = `Thought for ${fmtDur(m.ms || 0)}`;
      el.querySelector('.tl').textContent = el._label;
      el._ms = m.ms || 0; el.open = false; lastThought = el; curThink = null; thinkingNow = false; paintSpinner();
      updGroup(el.closest('.acts'));
    },
    thinkTokens(m) { if (lastThought) lastThought.querySelector('.tl').textContent = `${lastThought._label} · ${fmtTok(m.n)} tokens`; },
    tokens(m) { turnTokens = m.out; paintSpinner(); },
    tool(m) {
      if (m.name === 'ToolSearch') { hidden[m.id] = 1; return; }
      endBot();
      const p = present(m.name, m.input);
      mascot(p.live ? 'delivering' : p.kind === 'read' ? 'reading' : 'working');
      const arg = toolArg(m.name, m.input), inp = toolIn(m.name, m.input);
      const c = inGroup($(`<details class="card tline run${p.live ? ' sendy' : ''}"><summary><span class="ico">${p.ico}</span><span class="ttl">${esc(p.title)}</span>${arg ? `<span class="targ">${esc(arg)}</span>` : ''}${p.live ? '<span class="badge live">LIVE</span>' : p.dry ? '<span class="badge">dry run</span>' : p.kind === 'fleet' ? '<span class="badge">fleet</span>' : p.kind === 'proxy' ? '<span class="badge">network</span>' : ''}<span class="st"></span></summary><div class="body">${inp ? `<div class="io"><span class="iol">IN</span><pre>${esc(inp)}</pre></div>` : ''}</div></details>`));
      c._tool = m.name; cards[m.id] = c; updGroup(c.closest('.acts'));
    },
    toolResult(m) {
      if (hidden[m.id]) return;
      const c = cards[m.id]; if (!c) return;
      c.classList.remove('run'); if (m.error) { c.classList.add('error'); mascot('alarmed', 2500); } else if (running) mascot('working');
      c.querySelector('.st').textContent = m.error ? 'failed' : 'done';
      const body = c.querySelector('.body');
      const out = $('<div class="io"><span class="iol">OUT</span><div class="ioc"></div></div>'), oc = out.querySelector('.ioc');
      for (const x of m.content) {
        if (x.t === 'image') oc.appendChild($(`<img src="${x.v}">`));
        else { let v = x.v; try { v = JSON.stringify(JSON.parse(v), null, 2); } catch {} if (v.trim()) oc.appendChild($(`<pre>${esc(v.slice(0, 6000))}</pre>`)); }
      }
      if (oc.childNodes.length) body.appendChild(out);
      if (!body.childNodes.length) c.classList.add('nobody');
      updGroup(c.closest('.acts'));
      setWorking(running);
    },
    result(m) { if (m.error) { lastFailed = true; mascot('tired', 4000); } if (m.error) add($(`<div class="msg err">${esc(m.error)}</div>`)); },
    error(m) { lastFailed = true; mascot('tired', 4000); setWorking(false); add($(`<div class="msg err">${esc(m.text)}</div>`)); },
    done(m) { setWorking(false); endBot(); closeGroup(); if (m.ms) add($(`<div class="worked">${gl('spark', 12)} ${PAST[Math.floor(Math.random() * PAST.length)]} for ${fmtDur(m.ms)}${m.tokens ? ` · ↓ ${fmtTok(m.tokens)} tokens` : ''}${m.thinking ? ` (${fmtTok(m.thinking)} thinking)` : ''}</div>`)); if (!lastFailed) mascot('done', 3500); lastFailed = false; },
  };
  window.addEventListener('message', e => handlers[e.data.type]?.(e.data));

  // --- input -------------------------------------------------------------------------------------------------------
  // While Claude works, the button stops it if the box is empty, and queues what you typed if it isn't (Enter queues too).
  const hasDraft = () => !!input.value.trim() || attachments.length > 0;
  function renderGo() {
    const stop = running && !hasDraft();
    go.innerHTML = gl(stop ? 'stop' : 'up', 14); go.classList.toggle('stop', stop);
    go.title = stop ? 'Stop' : running ? 'Queue: sends when Claude finishes' : 'Send';
  }
  function submit() {
    if (running && !hasDraft()) return vscode.postMessage({ type: 'stop' });
    const { text: t, web } = takeWeb(input.value); if (!t && !attachments.length) return;
    if (t.startsWith('/') && runSlash(t)) return;
    input.value = ''; input.style.height = 'auto'; closeAt();
    vscode.postMessage({ type: 'send', text: t, attachments, web });
    attachments = []; renderAtts(); renderGo();
  }
  input.addEventListener('input', () => { if (running) renderGo(); });
  const queueEl = document.getElementById('queue');
  handlers.queue = m => {
    const items = m.items || [];
    queueEl.hidden = !items.length;
    if (!items.length) { queueEl.innerHTML = ''; return; }
    queueEl.innerHTML = `<div class="qh">${m.paused ? `<span>Paused · ${items.length} waiting</span><button class="ql" data-resume>${gl('play', 10)} Resume</button>`
      : `<span>Queued · ${items.length === 1 ? 'sends' : 'send one by one'} when Claude finishes</span>`}</div>`
      + items.map((q, i) => `<div class="qi"><span class="qn">${i + 1}</span><span class="qt">${esc(q.text || '(attachments only)')}</span>`
        + `${q.files ? `<span class="qf">${gl('file', 10)}${q.files}</span>` : ''}<button class="ib qx" data-unq="${esc(q.id)}" title="Remove from queue" aria-label="Remove from queue">${gl('x', 10)}</button></div>`).join('');
  };
  queueEl.addEventListener('click', e => {
    const x = e.target.closest('[data-unq]'); if (x) { vscode.postMessage({ type: 'unqueue', id: x.dataset.unq }); return; }
    if (e.target.closest('[data-resume]')) vscode.postMessage({ type: 'resumeQueue' });
  });
  go.onclick = submit;
  document.addEventListener('keydown', e => {
    if (!openOpts || running || input.value || e.metaKey || e.ctrlKey || e.altKey || !/^[1-9]$/.test(e.key)) return;
    const b = openOpts.querySelectorAll('.oi')[+e.key - 1]; if (!b) return;
    e.preventDefault(); b.classList.contains('other') ? b._open() : b.click();
  });
  document.addEventListener('keydown', e => { if (e.key !== 'Escape') return; if (!atMenu.hidden) return closeAt(); if (!menu.hidden) return closeMenu(); if (!histPanel.hidden) return closeHist(); if (running) vscode.postMessage({ type: 'stop' }); });
  input.addEventListener('keydown', e => { if (atKey(e)) return; if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(); } });
  const grow = () => { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; };
  input.addEventListener('input', grow);
  document.getElementById('ctitle').onclick = startRename;
  document.getElementById('new').onclick = () => vscode.postMessage({ type: 'newTab' });

  // --- chat history dropdown ---------------------------------------------------------------------------------------
  let chatId = null, histItems = [];
  const histPanel = document.getElementById('histPanel'), histQ = document.getElementById('histQ'), histList = document.getElementById('histList');
  const ago = t => { const s = (Date.now() - t) / 1000; return s < 60 ? 'now' : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`; };
  function renderHist() {
    const q = histQ.value.trim().toLowerCase();
    const items = histItems.filter(i => !q || i.title.toLowerCase().includes(q));
    histList.innerHTML = items.length ? items.map(i => `<div class="hi${i.id === chatId ? ' cur' : ''}" data-id="${i.id}">
        <span class="hd">${i.running ? `<span class="hr spin">${gl('spark', 11)}</span>` : i.open ? `<span class="ho">${gl('dot', 9)}</span>` : ''}</span>
        <span class="ht">${esc(i.title)}</span><span class="ha">${ago(i.updated)}</span>
        <button class="hx" data-del="${i.id}" title="Delete chat" aria-label="Delete chat">${gl('x', 11)}</button></div>`).join('')
      : `<div class="hempty">${histItems.length ? 'No matches' : 'No chats yet'}</div>`;
  }
  function openHist() { histPanel.hidden = false; histQ.value = ''; renderHist(); histQ.focus(); }
  function closeHist() { histPanel.hidden = true; }
  document.getElementById('hist').onclick = e => { e.stopPropagation(); histPanel.hidden ? openHist() : closeHist(); };
  histQ.oninput = renderHist;
  histList.onclick = e => {
    const del = e.target.closest('[data-del]');
    if (del) { e.stopPropagation(); vscode.postMessage({ type: 'delete', id: del.dataset.del }); return; }
    const row = e.target.closest('.hi');
    if (row) { vscode.postMessage({ type: 'open', id: row.dataset.id }); closeHist(); }
  };
  histPanel.onclick = e => e.stopPropagation();
  document.addEventListener('click', closeHist);
  histQ.addEventListener('keydown', e => {
    if (e.key === 'Escape') { closeHist(); input.focus(); }
    if (e.key === 'Enter') { const first = histList.querySelector('.hi'); if (first) { vscode.postMessage({ type: 'open', id: first.dataset.id }); closeHist(); } }
  });
  // --- mode menu (like Claude Code's) ---------------------------------------------------------------------
  const IC = {
    plan: '<path d="M4.5 2.5h7v11h-7z"/><path d="M6.5 5.5h3M6.5 8h3M6.5 10.5h2"/>',
    drafts: '<path d="M3 13l.9-3.4 6.6-6.6 2.5 2.5-6.6 6.6z"/><path d="M9.3 4.2l2.5 2.5"/>',
    sends: '<path d="M2.5 7.6l11-5.1-5.1 11-1.6-4.3z"/><path d="M6.8 9.2l6.7-6.7"/>',
    check: '<path d="M3.5 8.5l3 3 6-7"/>',
  };
  const svg = (k, n = 16) => `<svg viewBox="0 0 16 16" width="${n}" height="${n}" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round">${IC[k]}</svg>`;
  const MODE_ORDER = ['drafts', 'plan', 'sends']; // Shift+Tab order; must match extension.js MODES
  const MODE_INFO = {
    drafts: ['Drafts only', 'Reads Reddit and drafts comments and DMs. Nothing is posted.'],
    plan: ['Plan', 'Explores and lays out a plan first. Takes no actions.'],
    sends: ['Sends on', 'Can post real comments and DMs from your profile.'],
  };
  let ui = { mode: 'drafts', model: '' }, liveModel = '', menuIdx = 0;
  const menu = document.getElementById('modeMenu');
  const prettyModel = id => {
    if (!id) return 'Default';
    const p = id.replace(/\[.*\]$/, '').replace(/^claude-/, '').replace(/-\d{8}$/, '').split('-');
    const name = p.find(x => /^[a-z]+$/i.test(x)) || p[0];
    const ver = p.filter(x => /^\d+$/.test(x)).join('.');
    return name.charAt(0).toUpperCase() + name.slice(1) + (ver ? ' ' + ver : '');
  };
  function renderMode() {
    const btn = document.getElementById('send');
    btn.className = 'mode m-' + ui.mode;
    btn.querySelector('.mi').innerHTML = svg(ui.mode, 14);
    btn.querySelector('.ml').textContent = MODE_INFO[ui.mode][0];
    btn.title = MODE_INFO[ui.mode][1] + ' (⇧Tab to switch)';
    document.getElementById('model').innerHTML = `${esc(ui.model ? prettyModel(ui.model) : liveModel ? prettyModel(liveModel) : 'Default model')} <span class="car">${gl('caret', 11)}</span>`;
    if (!menu.hidden) renderMenu();
  }
  function renderMenu() {
    menu.innerHTML = `<div class="mh"><span>Mode</span><span><kbd>⇧</kbd><kbd>Tab</kbd> to switch</span></div>
      ${MODE_ORDER.map((k, i) => `<div class="mo${k === ui.mode ? ' sel' : ''}${i === menuIdx ? ' hot' : ''} m-${k}" data-mode="${k}">
        <span class="moi">${svg(k, 18)}</span>
        <span class="mot"><b>${MODE_INFO[k][0]}${k === 'sends' ? ' <i>LIVE</i>' : ''}</b><small>${MODE_INFO[k][1]}</small></span>
        <span class="mok">${k === ui.mode ? svg('check', 16) : ''}</span></div>`).join('')}
      <div class="mf">↑↓ choose · Enter select · Esc close</div>`;
  }
  function setMode(k) { // optimistic: the button updates now, the host persists and confirms
    if (!MODE_INFO[k]) return;
    ui.mode = k; renderMode();
    vscode.postMessage({ type: 'setMode', mode: k });
  }
  const cycleMode = () => setMode(MODE_ORDER[(MODE_ORDER.indexOf(ui.mode) + 1) % MODE_ORDER.length]);
  const openMenu = () => { if (typeof closePops === "function") closePops(); menuIdx = Math.max(0, MODE_ORDER.indexOf(ui.mode)); renderMenu(); menu.hidden = false; };
  const closeMenu = () => { menu.hidden = true; };
  document.getElementById('send').onclick = e => { e.stopPropagation(); menu.hidden ? openMenu() : closeMenu(); };
  menu.onclick = e => {
    e.stopPropagation();
    const mo = e.target.closest('[data-mode]');
    if (mo) { setMode(mo.dataset.mode); closeMenu(); input.focus(); }
  };
  document.addEventListener('click', closeMenu);
  // Shift+Tab works wherever focus is (textarea, buttons, menu), like Claude Code.
  document.addEventListener('keydown', e => {
    if (e.key === 'Tab' && e.shiftKey) {
      e.preventDefault(); e.stopPropagation();
      if (!menu.hidden) { menuIdx = (menuIdx + 1) % MODE_ORDER.length; setMode(MODE_ORDER[menuIdx]); }
      else cycleMode();
      return;
    }
    if (menu.hidden) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault(); menuIdx = (menuIdx + (e.key === 'ArrowDown' ? 1 : MODE_ORDER.length - 1)) % MODE_ORDER.length; renderMenu();
    } else if (e.key === 'Enter') { e.preventDefault(); setMode(MODE_ORDER[menuIdx]); closeMenu(); input.focus(); }
  }, true);

  // The webview files load fresh from disk, but the extension host only updates on a window reload.
  // If they disagree, say so instead of silently half-working.
  const UI_VERSION = '0.7.34';
  const stale = document.getElementById('stale');
  stale.querySelector('button').onclick = () => vscode.postMessage({ type: 'reload' });

  // --- composer toolbar: + menu, / commands, model picker -------------------------------------------------------------
  let attachments = [];
  const { atToken, hasWeb, withWeb, takeWeb, removeToken } = window.KestrelCompose;
  const attIcon = k => gl(k === 'file' ? 'file' : k === 'folder' ? 'folder' : 'snippet');
  const atts = document.getElementById('atts');
  function renderAtts() { // attachments only: web browsing is the inline @browser: token in the text box
    atts.innerHTML = attachments.map((a, i) => `<span class="att${a.kind === 'file' && a.read === null ? ' warn' : ''}${openable(a) ? ' open' : ''}"${a.note ? ` title="${esc(a.note)}"` : ''}${openAttrs(a)}>${a.kind === 'file' && isImage(a) ? gl('image') : attIcon(a.kind)} ${esc(a.label)}<button data-rm="${i}" title="Remove" aria-label="Remove">${gl('x', 10)}</button></span>`).join('');
    atts.hidden = !atts.innerHTML;
    if (running) renderGo();
  }
  atts.onclick = e => { const r = e.target.closest('[data-rm]'); if (!r) return; e.stopPropagation(); attachments.splice(+r.dataset.rm, 1); renderAtts(); input.focus(); };
  // Drag files in from Finder, the desktop or VS Code's Explorer, or paste a screenshot: they become attachments, like in Claude.
  // (VS Code passes a drop onto an editor-area tab to the page only while Shift is held; the Kestrel sidebar needs no Shift.)
  const dropzone = document.getElementById('dropzone');
  let dragDepth = 0;
  const URI_TYPES = ['application/vnd.code.uri-list', 'text/uri-list'];
  const carriesFiles = dt => !!dt && [...(dt.types || [])].some(t => t === 'Files' || URI_TYPES.includes(t));
  document.addEventListener('dragenter', e => { if (!carriesFiles(e.dataTransfer)) return; e.preventDefault(); dragDepth++; dropzone.hidden = false; });
  document.addEventListener('dragover', e => { if (!carriesFiles(e.dataTransfer)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
  document.addEventListener('dragleave', e => { if (!carriesFiles(e.dataTransfer)) return; if (--dragDepth <= 0) { dragDepth = 0; dropzone.hidden = true; } });
  document.addEventListener('drop', e => {
    if (!carriesFiles(e.dataTransfer)) return;
    e.preventDefault(); dragDepth = 0; dropzone.hidden = true;
    if (!document.getElementById('dash').hidden) setView('agent');
    const files = [...(e.dataTransfer.files || [])];
    if (files.length) { uploadFiles(files); return; }
    const uris = URI_TYPES.map(t => e.dataTransfer.getData(t)).find(Boolean) || '';
    const list = uris.split(/\r?\n/).map(x => x.trim()).filter(x => x && !x.startsWith('#'));
    if (list.length) vscode.postMessage({ type: 'attachUris', uris: list });
  });
  input.addEventListener('paste', e => {
    const files = [...((e.clipboardData && e.clipboardData.files) || [])];
    if (!files.length) return; // plain text pastes as usual
    e.preventDefault(); uploadFiles(files);
  });
  const MAX_UPLOAD = 30 * 1024 * 1024;
  const asBase64 = f => new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => bad(r.error); r.readAsDataURL(f); });
  async function uploadFiles(files) {
    const out = [], skipped = [];
    for (const f of files) {
      if (f.size > MAX_UPLOAD) { skipped.push(`${f.name} is over 30 MB`); continue; }
      const name = f.name && f.name !== 'image.png' ? f.name : `pasted-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.${(f.type.split('/')[1] || 'png').replace('jpeg', 'jpg')}`;
      try { out.push({ name, data: await asBase64(f) }); } catch { skipped.push(`${f.name || 'A folder'} couldn't be read (drag folders in from VS Code's Explorer)`); }
    }
    if (out.length) vscode.postMessage({ type: 'upload', files: out });
    if (skipped.length) attachNotice(skipped.join('. ') + '.');
  }
  function attachNotice(text) {
    const n = document.createElement('span'); n.className = 'att warn'; n.textContent = text;
    atts.hidden = false; atts.appendChild(n); setTimeout(() => { n.remove(); atts.hidden = !atts.children.length; }, 6000);
  }
  handlers.attachError = m => attachNotice(m.text);
  handlers.attach = m => { for (const it of m.items) if (!attachments.some(a => a.label === it.label && a.path === it.path)) attachments.push(it); renderAtts(); input.focus(); };
  const toggleWeb = () => { input.value = withWeb(input.value, !hasWeb(input.value)); input.focus(); input.setSelectionRange(input.value.length, input.value.length); grow(); };

  const pops = ['plusMenu', 'slashMenu', 'modelMenu', 'atMenu', 'clientMenu'].map(id => document.getElementById(id));
  const [plusMenu, slashMenu, modelMenu, atMenu, clientMenu] = pops;
  const closePops = () => pops.forEach(p => { p.hidden = true; });
  function openPop(p, html) { closePops(); closeMenu(); p.innerHTML = html; p.hidden = false; }
  pops.forEach(p => { p.onclick = e => e.stopPropagation(); });
  document.addEventListener('click', closePops);

  const PICON = {
    upload: '<path d="M8 10.5V2.5M5 5.5l3-3 3 3"/><path d="M2.5 10v2.5a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1V10"/>',
    context: '<path d="M4 2.5h5.5l2.5 2.5v8.5H4z"/><path d="M6 8.5c.7-.7 1.3.7 2 0s1.3.7 2 0M6 11c.7-.7 1.3.7 2 0s1.3.7 2 0"/>',
    web: '<circle cx="8" cy="8" r="5.5"/><path d="M2.5 8h11M8 2.5c-2 2-2 9 0 11M8 2.5c2 2 2 9 0 11"/>',
  };
  const picon = k => `<svg viewBox="0 0 16 16" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round">${PICON[k]}</svg>`;
  document.getElementById('plus').onclick = e => {
    e.stopPropagation();
    if (!plusMenu.hidden) return closePops();
    openPop(plusMenu, `<div class="pi" data-act="files">${picon('upload')}<span>Upload from computer</span></div>
      <div class="pi" data-act="context">${picon('context')}<span>Add context</span></div>
      <div class="pi" data-act="web">${picon('web')}<span>Browse the web</span>${hasWeb(input.value) ? '<span class="pk">on</span>' : ''}</div>`);
  };
  plusMenu.addEventListener('click', e => {
    const a = e.target.closest('[data-act]')?.dataset.act; if (!a) return;
    closePops();
    if (a === 'files') vscode.postMessage({ type: 'pickFiles' });
    else if (a === 'context') vscode.postMessage({ type: 'pickContext' });
    else toggleWeb();
  });


  // --- the @ picker: type @ for files, folders, the editor's selection, or @browser: to let Claude browse the web ------------
  const AT_ICON = {
    folder: '<path d="M2 4.5a1 1 0 0 1 1-1h3l1.5 1.5H13a1 1 0 0 1 1 1V12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z"/>',
    file: '<path d="M4 2h5l3 3v9H4z"/><path d="M9 2v3h3M6 8.5c.7-.7 1.3.7 2 0M6 11c.7-.7 1.3.7 2 0"/>',
    web: PICON.web, selection: '<path d="M3 4h10M3 8h6M3 12h10"/>',
  };
  const atIcon = k => `<svg viewBox="0 0 16 16" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round">${AT_ICON[k] || AT_ICON.file}</svg>`;
  let at = { tok: null, items: [], idx: 0, seq: 0, timer: null };
  const closeAt = () => { clearTimeout(at.timer); at.tok = null; at.items = []; atMenu.hidden = true; };
  function renderAt() {
    if (!at.items.length) return closeAt();
    openPop(atMenu, at.items.map((it, i) => `<div class="pi at-i${i === at.idx ? ' hot' : ''}" data-i="${i}">${atIcon(it.kind)}<span class="an">${esc(it.name)}${it.kind === 'folder' ? '/' : ''}</span><span class="ad">${esc(it.dir || '')}</span></div>`).join(''));
    atMenu.querySelector('.hot')?.scrollIntoView({ block: 'nearest' });
  }
  function updateAt() {
    const tok = atToken(input.value, input.selectionStart);
    if (!tok || input.value.startsWith('/')) return closeAt();
    at.tok = tok; clearTimeout(at.timer);
    at.timer = setTimeout(() => vscode.postMessage({ type: 'atQuery', q: tok.q, seq: ++at.seq }), 50);
  }
  handlers.atItems = m => { if (m.seq !== at.seq || !at.tok) return; at.items = m.items || []; at.idx = 0; renderAt(); };
  function chooseAt(i) {
    const it = at.items[i], tok = at.tok; if (!it || !tok) return;
    closeAt();
    if (it.kind === 'web') { // becomes the inline @browser: token
      input.value = input.value.slice(0, tok.start) + '@browser: ' + input.value.slice(tok.end).replace(/^ /, '');
      input.setSelectionRange(tok.start + 10, tok.start + 10);
    } else {
      const r = removeToken(input.value, tok);
      input.value = r.text; input.setSelectionRange(r.caret, r.caret);
      const a = it.kind === 'selection' ? { kind: 'snippet', label: it.label, text: it.text, lang: it.lang } : { kind: it.kind, path: it.path, label: it.label };
      if (!attachments.some(x => x.kind === a.kind && x.path === a.path && x.label === a.label)) attachments.push(a);
      renderAtts();
    }
    input.focus(); grow();
  }
  // true when the key was the picker's
  function atKey(e) {
    if (atMenu.hidden || !at.items.length) return false;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at.idx = (at.idx + (e.key === 'ArrowDown' ? 1 : -1) + at.items.length) % at.items.length; renderAt(); return true; }
    if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); chooseAt(at.idx); return true; }
    return false;
  }
  atMenu.addEventListener('mousedown', e => e.preventDefault()); // keep the caret in the text box
  atMenu.addEventListener('click', e => { const it = e.target.closest('[data-i]'); if (it) chooseAt(+it.dataset.i); });
  input.addEventListener('input', updateAt);
  input.addEventListener('click', updateAt);
  input.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== input) closeAt(); }, 120));

  // models: ids from the current Claude family; '' = whatever the claude CLI defaults to
  const MODELS = [['', 'Default', 'Your Claude Code default'], ['claude-opus-5-5', 'Opus 5.5', 'Most capable'], ['claude-sonnet-5-5', 'Sonnet 5.5', 'Fast and capable'],
    ['claude-haiku-5-5', 'Haiku 5.5', 'Fastest'], ['claude-fable-5-2', 'Fable 5.2', '']];
  function openModelMenu() {
    openPop(modelMenu, `<div class="ph">Model</div>` + MODELS.map(([id, name, d]) => `<div class="pi${id === ui.model ? ' sel' : ''}" data-model="${id}">
      <span class="pm"><b>${name}</b>${d ? `<small>${d}</small>` : ''}</span>${id === ui.model ? svg('check', 15) : ''}</div>`).join('')
      + `<div class="mf">Applies from the next message</div>`);
  }
  document.getElementById('model').onclick = e => { e.stopPropagation(); modelMenu.hidden ? openModelMenu() : closePops(); };
  modelMenu.addEventListener('click', e => {
    const it = e.target.closest('[data-model]'); if (!it) return;
    ui.model = it.dataset.model; liveModel = ''; renderMode(); closePops(); input.focus();
    vscode.postMessage({ type: 'setModel', model: ui.model });
  });

  // clients: which of the agency's clients this chat works for. One client locks the Kestrel tools to its sessions (the server
  // enforces it); "All clients" lets Claude work for any of them, one at a time. Applies from the next message.
  let clientsList = [], chatClient = null;
  const clientBtn = document.getElementById('client');
  function renderClient() {
    clientBtn.hidden = !clientsList.length && !chatClient;
    clientBtn.innerHTML = `${gl('briefcase', 12)}<span class="cn">${esc(chatClient ? chatClient.name : 'All clients')}</span>`;
    clientBtn.classList.toggle('on', !!chatClient);
    clientBtn.title = chatClient ? `This chat works for ${chatClient.name} only. Click to change.` : 'This chat can work for any client. Click to pick one.';
  }
  function openClientMenu() {
    const row = (id, name, d) => `<div class="pi${(chatClient ? chatClient.id : null) === id ? ' sel' : ''}" data-client="${id ?? ''}">
      <span class="pm"><b>${esc(name)}</b>${d ? `<small>${esc(d)}</small>` : ''}</span>${(chatClient ? chatClient.id : null) === id ? svg('check', 15) : ''}</div>`;
    openPop(clientMenu, `<div class="ph">Client</div>` + row(null, 'All clients', 'Every client')
      + clientsList.map(c => row(c.id, c.name, 'Only this client')).join('') + `<div class="mf">Applies from the next message</div>`);
  }
  clientBtn.onclick = e => { e.stopPropagation(); clientMenu.hidden ? openClientMenu() : closePops(); };
  function pickClient(id) {
    const next = id ? clientsList.find(c => c.id === id) || null : null;
    chatClient = next; renderClient(); closePops(); input.focus();
    vscode.postMessage({ type: 'setClient', id: next ? next.id : null }); // the extension adds the "Now working for…" line to the chat
  }
  clientMenu.addEventListener('click', e => {
    const it = e.target.closest('[data-client]'); if (!it) return;
    pickClient(it.dataset.client ? Number(it.dataset.client) : null);
  });
  // `/client <name>`: the clients whose name matches (all of them for an empty query), "All clients" first.
  function clientMatches(q) {
    q = q.trim().toLowerCase();
    const all = { id: null, name: 'All clients' };
    if (!q) return [all, ...clientsList];
    const hits = clientsList.filter(c => c.name.toLowerCase().startsWith(q)).concat(clientsList.filter(c => !c.name.toLowerCase().startsWith(q) && c.name.toLowerCase().includes(q)));
    return ('all clients'.startsWith(q) || q === 'all' ? [all] : []).concat(hits);
  }
  handlers.clients = m => { clientsList = m.clients || []; renderClient(); };
  handlers.client = m => { chatClient = m.client || null; renderClient(); if (typeof renderLive === 'function') renderLive(); };
  handlers.clientError = m => add($(`<div class="msg err">${esc(m.text)}</div>`));
  handlers.clientNote = m => { closeGroup(); add($(`<div class="worked" data-client-note>${gl('briefcase', 12)} ${esc(m.text)}</div>`)); };

  // live: what every session is doing right now and what the team just did (the extension host polls it every few seconds)
  const KIND_ICON = { dm: 'mail', reply: 'reply', comment: 'chat', upvote: 'up', post: 'file', lead: 'target' };
  const LV_PAST = { dm: 'DMed', lead: 'queued', reply: 'replied to', comment: 'commented on', upvote: 'upvoted', post: 'posted' };
  const LV_NOW = { dm: 'DMing', lead: 'queuing', reply: 'replying to', comment: 'commenting on', upvote: 'upvoting', post: 'posting' };
  const agoS = t => { const s = Math.max(0, Math.round(Date.now() / 1000 - t)); return s < 60 ? 'just now' : s < 3600 ? `${Math.floor(s / 60)}m ago` : `${Math.floor(s / 3600)}h ago`; };
  const evLine = e => {
    const what = ['dm', 'lead', 'reply'].includes(e.kind) ? `u/${e.target}` : e.title ? `"${String(e.title).slice(0, 50)}"` : 'a thread';
    const verb = e.status === 'claimed' ? `is ${LV_NOW[e.kind] || e.kind}` : e.status === 'failed' ? `couldn't ${e.kind === 'dm' ? 'DM' : e.kind}` : (LV_PAST[e.kind] || e.kind);
    return `${e.profile || 'An account'} ${verb} ${what}`;
  };
  let live = null;
  const liveChip = document.getElementById('live'), livePanel = document.getElementById('livePanel');
  function renderLive() {
    if (!live) { liveChip.hidden = true; return; }
    const mine = x => !chatClient || x.client_id === chatClient.id; // a chat for one client shows that client's work
    const working = (live.working || []).filter(mine), events = (live.events || []).filter(mine);
    liveChip.hidden = false;
    liveChip.className = 'chip btn' + (working.length ? ' ok' : '');
    liveChip.innerHTML = `<span class="${working.length ? 'pulse' : ''}">${gl('dot', 8)}</span> ${working.length ? `${working.length} running` : 'Right now'}`;
    liveChip.setAttribute('aria-expanded', String(!livePanel.hidden));
    if (livePanel.hidden) return;
    const row = (ic, text, sub, cls = '') => `<div class="lv${cls}">${gl(ic, 13)}<span class="lt">${esc(text)}</span>${sub ? `<span class="ls">${esc(sub)}</span>` : ''}</div>`;
    livePanel.innerHTML = `<div class="lh">Now${chatClient ? ` · ${esc(chatClient.name)}` : ''}</div>`
      + (working.length ? working.map(w => row('pulse', `${w.profile || 'An account'}${w.client && !chatClient ? ` (${w.client})` : ''}: ${w.doing}`, agoS(w.updated), ' now')).join('')
        : `<div class="lv mut">${gl('dot', 9)}<span class="lt">Nothing is running.</span></div>`)
      + `<div class="lh">Last 2 hours</div>`
      + (events.length ? events.slice(0, 15).map(e => row(KIND_ICON[e.kind] || 'target', evLine(e) + (e.subreddit ? ` · r/${e.subreddit}` : ''), agoS(e.updated || e.at), e.status === 'claimed' ? ' now' : e.status === 'failed' ? ' mut' : '')).join('')
        : `<div class="lv mut">${gl('dot', 9)}<span class="lt">Nothing yet.</span></div>`);
  }
  liveChip.onclick = e => { e.stopPropagation(); livePanel.hidden = !livePanel.hidden; renderLive(); };
  livePanel.onclick = e => e.stopPropagation();
  document.addEventListener('click', () => { if (!livePanel.hidden) { livePanel.hidden = true; renderLive(); } });
  handlers.activity = m => { live = { working: m.working || [], events: m.events || [] }; renderLive(); };
  setInterval(() => { if (!livePanel.hidden) renderLive(); }, 30000); // "3m ago" keeps moving

  // Home: the dashboard. The button at the top left swaps between Home (everything at a glance) and Agent (the chat).
  const viewBtn = document.getElementById('view'), dash = document.getElementById('dash'), footer = document.querySelector('footer');
  let view = 'agent', dashData = null, dashErr = '', dashTimer = null;
  const openCards = new Set();
  function setView(v) {
    view = v === 'home' ? 'home' : 'agent';
    vscode.setState({ ...(vscode.getState() || {}), view });
    const home = view === 'home';
    viewBtn.innerHTML = home ? `${gl('k', 16)}<span>Agent</span>` : `${gl('home', 13)}<span>Home</span>`;
    viewBtn.title = home ? 'Back to the agent chat' : 'Dashboard: your clients, their sessions and what the team is doing';
    viewBtn.setAttribute('aria-label', home ? 'Agent' : 'Home');
    dash.hidden = !home; log.hidden = home; footer.hidden = home;
    document.getElementById('ctitle').hidden = home; document.getElementById('dtitle').hidden = !home;
    document.getElementById('hist').hidden = home; document.getElementById('new').hidden = home;
    clearInterval(dashTimer);
    if (home) {
      closeHist(); closePops(); renderDash();
      vscode.postMessage({ type: 'dashboard' });
      dashTimer = setInterval(() => vscode.postMessage({ type: 'dashboard' }), 8000);
    } else input.focus();
  }
  viewBtn.onclick = () => setView(view === 'home' ? 'agent' : 'home');
  const stat = (label, value, sub, tone) => `<div class="dst${tone ? ' ' + tone : ''}"><div class="dsv">${esc(value)}</div><div class="dsl">${esc(label)}</div>${sub ? `<div class="dss">${esc(sub)}</div>` : ''}</div>`;
  const sessState = x => x.doing ? ['pulse', x.doing, ' now'] : x.open_here ? ['dot', 'Open', ' ok'] : x.in_use_by ? ['dot', `${x.in_use_by} is using it`, ''] : !x.proxy ? ['warn', 'No proxy', ' bad'] : ['dot', 'Closed', ' mut'];
  let dashFlash = '', modalCid = null, modalBusy = false, todoAdding = false;
  const todoOpen = new Set(), todoShut = new Set(); // groups you opened / closed (they start folded, except Today)
  // what the client needs next, in order: sessions, then its product, then the agent
  const clientStatus = c => !c.sessions.length ? ['No proxies', 'warn'] : !c.has_setup ? ['No product', 'warn']
    : c.working ? ['Running', 'live'] : c.open ? [`${c.open} open`, 'ok'] : ['Ready', 'ok'];
  function renderDash() {
    if (!dashData) { dash.innerHTML = `<div class="dmsg">${dashErr ? esc(dashErr) : 'Loading the dashboard…'}</div>`; return; }
    const d = dashData;
    const working = live ? live.working : d.working, recent = live ? live.events : d.recent;
    const used = k => d.limits[k] && d.limits[k].cap ? `${d.limits[k].used}/${d.limits[k].cap}` : String(d.today[k] || 0);
    const cell = (value, label, hot) => `<div class="dsc${String(value) === '0' ? ' zero' : ''}${hot ? ' hot' : ''}"><b>${esc(value)}</b><span>${esc(label)}</span></div>`;
    const flash = dashFlash ? `<div class="dflash">${gl('check', 13)}<span>${esc(dashFlash)}</span></div>` : ''; // shows on every section
    let h = '<div class="dstrip">' + cell(working.length, 'running', working.length > 0) + cell(`${d.open_now}/${d.max_open}`, 'open browsers')
      + cell(used('dm'), 'DMs today') + cell(used('comment'), 'comments today') + cell(used('post'), 'posts today') + '</div>';
    const all = d.clients.flatMap(c => c.sessions).concat(d.unfiled);
    const noProxy = all.filter(x => !x.proxy).length;
    if (noProxy) h += `<div class="dwarn">${gl('warn', 13)}<span>${esc(plural(noProxy, 'browser'))} ${noProxy === 1 ? 'has' : 'have'} no proxy.</span></div>`;
    if (d.stuck) h += `<div class="dwarn">${gl('warn', 13)}<span>${esc(plural(d.stuck, 'task'))} got stuck. Close and reopen the browser that was doing it.</span></div>`;
    const ovTop = h; h = '';
    h += `<div class="dh"><span>Clients</span><span class="sp"></span><button class="dl" data-act="newClient">${gl('plus', 12)} New client</button></div>`;
    if (!d.clients.length) h += `<div class="dempty"><b>No clients yet.</b> Add one to get started.<div class="dacts"><button class="db pri" data-act="newClient">${gl('plus', 12)} New client</button><button class="db" data-act="openApp">${gl('ext', 12)} Open Kestrel app</button></div></div>`;
    for (const c of d.clients) {
      const open = openCards.has(c.id), t = c.today, [stText, stTone] = clientStatus(c);
      const ready = c.sessions.length && c.has_setup;
      const meta = [plural(c.sessions.length, 'browser'), t.dms ? plural(t.dms, 'DM') + ' today' : '', t.comments ? plural(t.comments, 'comment') + ' today' : ''].filter(Boolean).join(' · ');
      h += `<div class="dcard${c.working ? ' busy' : ''}" data-client-card="${esc(c.name)}">
        <div class="dctop"><button class="dct" data-act="toggle" data-cid="${c.id}" aria-expanded="${open}">${gl('briefcase', 14)}<b>${esc(c.name)}</b>
          <span class="dpill ${stTone}">${stTone === 'live' ? gl('pulse', 10) : ''}${esc(stText)}</span><span class="sp"></span><span class="dchev${open ? ' dopen' : ''}">${gl('chev', 11)}</span></button></div>
        ${c.notes ? `<div class="dnote">${esc(c.notes)}</div>` : ''}
        ${c.poc_name || c.poc_email ? `<div class="dmeta">${gl('user', 11)} ${esc([c.poc_name, c.poc_email].filter(Boolean).join(' · '))}</div>` : ''}
        ${ready ? `<div class="dmeta">${esc(meta)}</div>` : `<div class="dsteps">${[
          [c.sessions.length > 0, c.sessions.length ? plural(c.sessions.length, 'browser') : 'Add proxies', 'add', 'Add proxies'],
          [!!c.has_setup, c.has_setup ? 'Product added' : 'Add what they sell', 'setup', 'Add product'],
          [false, 'Start', 'run', ''],
        ].map(([done, txt, act, btn], i, arr) => {
          const next = !done && arr.slice(0, i).every(x => x[0]);
          return `<div class="dstep${done ? ' done' : next ? ' next' : ''}"><span class="dnum">${done ? gl('check', 11) : i + 1}</span><span>${esc(txt)}</span>${next && btn ? `<button class="db pri sm" data-act="${act}" data-cid="${c.id}">${esc(btn)}</button>` : ''}</div>`;
        }).join('')}</div>`}
        ${open ? '' : c.sessions.filter(x => x.doing).map(x => `<div class="drow now">${gl('pulse', 12)}<span><b>${esc(x.name)}</b> ${esc(x.doing)}</span></div>`).join('')}
        ${open ? `<div class="dsess">${c.sessions.map(x => { const [ic, txt, cls] = sessState(x); return `<div class="drow${cls}">${gl(ic, 12)}<span><b>${esc(x.name)}</b>${x.proxy_name ? ` <span class="dmut">${esc(x.proxy_name)}</span>` : ''}</span><span class="dside">${esc(txt)}</span></div>`; }).join('') || '<div class="drow mut"><span>No browsers yet.</span></div>'}</div>` : ''}
        <div class="dacts">${ready ? `<button class="db pri" data-act="run" data-cid="${c.id}">${gl('play', 11)} Start</button>` : ''}
          ${c.sessions.length ? `<button class="db" data-act="add" data-cid="${c.id}">${gl('plus', 11)} Add proxies</button>` : ''}
          <button class="db" data-act="chat" data-cid="${c.id}">${gl('chat', 12)} Chat</button>
          ${c.sheet_url ? `<button class="db" data-act="sheet" data-cid="${c.id}" title="See ${esc(c.name)}'s tracker sheet">${gl('sheet', 12)} Tracker</button>` : ''}
          ${c.poc_email ? `<button class="db" data-act="email" data-cid="${c.id}" title="Email ${esc(c.poc_name || c.name)}">${gl('mail', 12)} Email</button>` : ''}
          <button class="db" data-act="contact" data-cid="${c.id}" title="Who our emails to ${esc(c.name)} go to">${gl('user', 12)} ${c.poc_email ? 'Contact' : 'Add contact'}</button></div>
      </div>`;
    }
    if (d.unfiled.length) h += `<div class="dh"><span>No client</span></div><div class="dcard">${d.unfiled.map(x => { const [ic, txt, cls] = sessState(x); return `<div class="drow${cls}">${gl(ic, 12)}<span><b>${esc(x.name)}</b></span><span class="dside">${esc(txt)}</span></div>`; }).join('')}</div>`;
    const secClients = h; h = '';
    // Claude's to-do list: the team's recurring operations, laid out like a to-do app. Today first; waiting / unscheduled / done fold away.
    const todos = d.todos || [];
    const by = st => todos.filter(t => t.state === st);
    const due = by('due'), done = by('done'), waiting = by('needs_how'), later = by('unscheduled');
    const EVERY = { daily: 'Daily', weekly: 'Weekly', once: 'Once' };
    const meta = t => [t.every ? `${gl('repeat', 10)}${esc(EVERY[t.every] || '')}` : '', t.client ? esc(t.client) : '',
      t.state === 'done' && t.done_note ? esc(t.done_note) : '', t.state === 'needs_how' ? 'Needs how-to' : ''].filter(Boolean).join('<span class="tdot">·</span>');
    const item = t => { const isDone = t.state === 'done', locked = t.state === 'needs_how', m = meta(t);
      return `<div class="ti${isDone ? ' done' : ''}${locked ? ' locked' : ''}" data-todo="${t.id}">
        <button class="tc" data-act="todoTick" data-tid="${t.id}" aria-label="${isDone ? `Mark "${esc(t.title)}" not done` : `Mark "${esc(t.title)}" done`}"${locked ? ' disabled title="Waiting for a how-to"' : ''}>${gl('check', 10)}</button>
        <div class="tb"><div class="tt">${esc(t.title)}</div>${m ? `<div class="tm">${m}</div>` : ''}</div></div>`; };
    const group = (key, label, list, openByDefault) => {
      if (!list.length) return '';
      const open = todoOpen.has(key) ? true : todoShut.has(key) ? false : openByDefault;
      return `<button class="tg" data-act="todoGroup" data-g="${key}" aria-expanded="${open}"><span class="tgc${open ? ' open' : ''}">${gl('chev', 10)}</span>${esc(label)}<span class="tgn">${list.length}</span></button>`
        + (open ? list.map(item).join('') : '');
    };
    const scheduled = due.length + done.length;
    h += `<div class="dh"><span>To-do</span><span class="dsub">Claude does these</span><span class="sp"></span>${due.length ? `<button class="db pri sm" data-act="todoRun">${gl('play', 10)} Do today's list</button>` : ''}</div><div class="tl">`;
    if (scheduled) h += `<div class="tprog"><div class="tbar"><i style="width:${Math.round(done.length / scheduled * 100)}%"></i></div><span>${done.length} of ${scheduled} done today</span></div>`;
    h += due.length ? due.map(item).join('') : todos.length ? `<div class="tempty">${gl('check', 12)} ${scheduled ? 'All done for today' : 'Nothing due today'}</div>` : '<div class="tempty">Nothing on the list yet.</div>';
    h += group('waiting', 'Waiting for how-to', waiting, false) + group('later', 'No schedule', later, false) + group('done', 'Done', done, false);
    h += todoAdding ? `<div class="tnew"><span class="tc ghost"></span><input id="todoNew" placeholder="What needs doing?" maxlength="200" aria-label="New to-do"><button class="db pri sm" data-act="todoSave">Add</button></div>`
      : `<button class="tadd" data-act="todoAdd">${gl('plus', 12)} Add a to-do</button>`;
    h += '</div>';
    const secTodo = h; h = '';
    h += docsSection(d);
    const secDocs = h; h = '';
    h += chatsSection();
    const secChats = h; h = '';
    h += '<div class="dh"><span>Right now</span></div>';
    const items = working.map(w => `<div class="drow now">${gl('pulse', 12)}<span><b>${esc(w.profile || 'An account')}</b>${w.client ? ` <span class="dmut">${esc(w.client)}</span>` : ''} ${esc(w.doing)}</span></div>`)
      .concat((recent || []).slice(0, 10).map(e => `<div class="drow${e.status === 'claimed' ? ' now' : e.status === 'failed' ? ' mut' : ''}">${gl(KIND_ICON[e.kind] || 'target', 12)}<span>${esc(evLine(e))}${e.subreddit ? ` <span class="dmut">r/${esc(e.subreddit)}</span>` : ''}</span><span class="dside">${esc(agoS(e.updated || e.at))}</span></div>`));
    h += items.length ? `<div class="dcard">${items.join('')}</div>` : `<div class="dquiet">${gl('dot', 8)} Nothing is running.</div>`;
    const li = d.linkedin && !d.linkedin.error ? d.linkedin : null;
    const counts = { clients: d.clients.length, documents: allDocs ? allDocs.length : (d.documents_total ?? (d.documents || []).length), chats: histItems.length, todo: due.length,
      linkedin: li ? (li.wins || []).length + (li.flags || []).filter(f => f.kind === 'flag' || f.kind === 'reply').length : 0 };
    const tile = (sec, n, label) => `<button class="otile" data-act="section" data-sec="${sec}"><b>${n}</b><span>${esc(label)}</span></button>`;
    const overview = ovTop + `<div class="otiles">${tile('clients', counts.clients, counts.clients === 1 ? 'client' : 'clients')}`
      + `${tile('documents', counts.documents, counts.documents === 1 ? 'document' : 'documents')}${tile('chats', counts.chats, counts.chats === 1 ? 'chat' : 'chats')}`
      + `${tile('todo', due.length, 'to-dos due')}${li && (li.wins || []).length ? tile('linkedin', li.wins.length, li.wins.length === 1 ? 'LinkedIn yes' : 'LinkedIn yeses') : ''}</div>` + h;
    const body = { overview, clients: secClients, documents: secDocs, linkedin: linkedinSection(d.linkedin), chats: secChats, todo: secTodo, backups: backupsSection() }[section] || overview;
    dash.innerHTML = `<div class="dwrap"><nav class="dnav" aria-label="Sections">${SECTIONS.map(x => `<button class="dni${x.id === section ? ' on' : ''}" data-act="section" data-sec="${x.id}" title="${esc(x.label)}"${x.id === section ? ' aria-current="page"' : ''}>`
      + `${gl(x.icon, 14)}<span>${esc(x.label)}</span>${counts[x.id] ? `<i>${counts[x.id]}</i>` : ''}</button>`).join('')}</nav><div class="dmain">${flash}${body}</div></div>`;
  }

  // ---- the Home dashboard's sections: one line each in SECTIONS (new parts go here), and a renderer per section.
  const SECTIONS = [
    { id: 'overview', label: 'Overview', icon: 'home' }, { id: 'clients', label: 'Clients', icon: 'briefcase' },
    { id: 'documents', label: 'Documents', icon: 'folder' }, { id: 'linkedin', label: 'LinkedIn', icon: 'linkedin' }, { id: 'chats', label: 'Chats', icon: 'chat' }, { id: 'todo', label: 'To-do', icon: 'list' },
    { id: 'backups', label: 'Backups', icon: 'safe' },
  ];
  const TRASH = ':trash'; // the Trash "folder" (a marker no client name starts with)
  const NOCLIENT = ':noclient'; // documents not tied to a client (only ever from before they had to be)
  const folderLabel = n => n === NOCLIENT ? 'Not linked to a client' : n;
  let section = (vscode.getState() || {}).section || 'overview', allDocs = null, docFolder = null, docKind = 'all', chatQ = '';
  function goSection(sec) {
    section = SECTIONS.some(x => x.id === sec) ? sec : 'overview';
    vscode.setState({ ...(vscode.getState() || {}), section });
    if (section === 'documents') vscode.postMessage({ type: 'documents' });
    if (section === 'backups') vscode.postMessage({ type: 'backups' });
    renderDash(); dash.scrollTop = 0;
  }
  let trashDocs = [];
  handlers.documents = m => { allDocs = m.items || []; trashDocs = m.trash || []; if (view === 'home') renderDash(); };
  const fmtAmt = (a, c) => a == null ? '' : `${c || 'INR'} ${Number(a).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const docRow = x => `<div class="drowwrap"><button class="crow" data-act="openDoc" data-doc="${x.id}" title="Preview ${esc(x.number)}">`
    + `<span class="cst">${gl(x.kind === 'invoice' ? 'file' : 'agreement', 12)}</span><span class="ct">${x.name ? `<b>${esc(x.name)}</b> <span class="dmut">${esc(x.number)}</span>` : `<b>${esc(x.number)}</b> ${x.kind === 'invoice' ? 'Invoice' : 'Agreement'}`}</span>`
    + `${x.missing && (x.missing.length || x.missing > 0) ? `<span class="dmut cq warn">${Array.isArray(x.missing) ? x.missing.length : x.missing} missing</span>` : ''}`
    + `${x.amount != null ? `<span class="dmut cc">${esc(fmtAmt(x.amount, x.currency))}</span>` : ''}<span class="dmut cc">${esc(x.date || '')}</span>`
    + `<span class="dpill st-${esc(x.status)}">${esc(x.status)}</span></button>`
    + `<button class="cdel cren" data-act="renameDoc" data-doc="${x.id}" title="Rename ${esc(x.name || x.number)}" aria-label="Rename ${x.kind} ${esc(x.number)}">${gl('pencil', 12)}</button>`
    + `<button class="cdel" data-act="deleteDoc" data-doc="${x.id}" title="Delete ${esc(x.number)}" aria-label="Delete ${x.kind} ${esc(x.number)}">${gl('trash', 12)}</button></div>`;
  // Documents: a folder per client (every client has one, even before its first document); inside, invoices and agreements.
  function docsSection(d) {
    const docs = allDocs || d.documents || [];
    // a folder per client: the documents tied to that client (by id, so a renamed client keeps its documents)
    const ids = Object.fromEntries(d.clients.map(c => [c.name, c.id]));
    const unlinked = docs.filter(x => !x.client_id || !d.clients.some(c => c.id === x.client_id));
    const names = d.clients.map(c => c.name).concat(unlinked.length ? [NOCLIENT] : []).sort((a, b) => a === NOCLIENT ? 1 : b === NOCLIENT ? -1 : a.localeCompare(b));
    const byClient = n => n === NOCLIENT ? unlinked : docs.filter(x => x.client_id === ids[n]);
    if (docFolder === TRASH) { // deleted documents still kept as a copy: restore, or delete for good
      let h = `<div class="dcrumb"><button class="dl" data-act="docFolder" data-folder="">${gl('folder', 12)} Documents</button><span>${gl('chev', 10)}</span><b>Trash</b><span class="sp"></span>`
        + `${trashDocs.length ? `<button class="dl warnl" data-act="trash" data-op="empty" data-doc="0">${gl('trash', 12)} Empty trash</button>` : ''}</div>`;
      h += `<div class="dquiet">${gl('trash', 12)} Deleted documents. Restore one to put it back in its client's folder, or delete it for good.</div>`;
      h += trashDocs.length ? `<div class="dcard dchats">${trashDocs.map(x => `<div class="drowwrap trow"><span class="cst">${gl(x.kind === 'invoice' ? 'file' : 'agreement', 12)}</span>`
          + `<span class="ct"><b>${esc(x.number)}</b> ${x.kind === 'invoice' ? 'Invoice' : 'Agreement'} · ${esc(x.client)}</span>`
          + `${x.amount != null ? `<span class="dmut cc">${esc(fmtAmt(x.amount, x.currency))}</span>` : ''}`
          + `<button class="db sm" data-act="trash" data-op="restore" data-doc="${x.id}">Restore</button>`
          + `<button class="db sm danger" data-act="trash" data-op="erase" data-doc="${x.id}">Delete for good</button></div>`).join('')}</div>`
        : `<div class="dquiet">${gl('check', 12)} The trash is empty.</div>`;
      return h;
    }
    if (docFolder && names.some(n => n === docFolder)) {
      const mine = byClient(docFolder), shown = mine.filter(x => docKind === 'all' || x.kind === docKind);
      const tab = (k, label, n) => `<button class="dtab${docKind === k ? ' on' : ''}" data-act="docKind" data-kind="${k}">${esc(label)} <i>${n}</i></button>`;
      let h = `<div class="dcrumb"><button class="dl" data-act="docFolder" data-folder="">${gl('folder', 12)} Documents</button><span>${gl('chev', 10)}</span><b>${esc(folderLabel(docFolder))}</b><span class="sp"></span>`
        + `${mine.length ? `<button class="dl" data-act="revealDocs" data-doc="${mine[0].id}">${gl('ext', 12)} Show in Finder</button>` : ''}</div>`;
      h += `<div class="dtabs">${tab('all', 'All', mine.length)}${tab('invoice', 'Invoices', mine.filter(x => x.kind === 'invoice').length)}${tab('agreement', 'Agreements', mine.filter(x => x.kind === 'agreement').length)}`
        + (docFolder === NOCLIENT ? '</div><div class="dquiet">These were made before every document had to belong to a client. Add the client and they move into their folder.</div>'
          : `<span class="sp"></span><button class="db sm" data-act="newDoc" data-kind="invoice" data-client="${esc(docFolder)}">${gl('plus', 10)} Invoice</button>`
          + `<button class="db sm" data-act="newDoc" data-kind="agreement" data-client="${esc(docFolder)}">${gl('plus', 10)} Agreement</button></div>`);
      const unpaid = mine.filter(x => x.kind === 'invoice' && (x.status === 'sent' || x.status === 'draft'));
      if (unpaid.length) h += `<div class="dquiet">${gl('file', 12)} ${unpaid.length} unpaid invoice${unpaid.length === 1 ? '' : 's'} · ${esc(fmtAmt(unpaid.reduce((a, x) => a + (x.amount || 0), 0), unpaid[0].currency))}</div>`;
      h += shown.length ? `<div class="dcard dchats">${shown.map(docRow).join('')}</div>`
        : `<div class="dquiet">${gl('file', 12)} No ${docKind === 'all' ? 'documents' : docKind + 's'} for ${esc(folderLabel(docFolder))} yet.</div>`;
      return h;
    }
    let h = `<div class="dh"><span>Documents</span><span class="dsub">a folder for each client</span><span class="sp"></span><button class="dl" data-act="newDoc" data-kind="invoice">${gl('plus', 12)} New</button></div>`;
    if (!names.length) return h + `<div class="dquiet">${gl('folder', 12)} No clients or documents yet.</div>`;
    h += '<div class="dfolders">' + names.map(n => {
      const mine = byClient(n), inv = mine.filter(x => x.kind === 'invoice').length, agr = mine.length - inv;
      const last = mine.map(x => x.date).sort().pop();
      return `<button class="dfold${n === NOCLIENT ? ' dtrash' : ''}" data-act="docFolder" data-folder="${esc(n)}" title="Open ${esc(folderLabel(n))}">${gl('folder', 18)}<b>${esc(folderLabel(n))}</b>`
        + `<span>${mine.length ? [inv ? `${inv} invoice${inv === 1 ? '' : 's'}` : '', agr ? `${agr} agreement${agr === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ') : 'Empty'}</span>`
        + `${last ? `<span class="dmut">Last: ${esc(last)}</span>` : ''}</button>`;
    }).join('') + (trashDocs.length ? `<button class="dfold dtrash" data-act="docFolder" data-folder="${TRASH}" title="Deleted documents">${gl('trash', 18)}<b>Trash</b>`
      + `<span>${trashDocs.length} deleted</span><span class="dmut">Restore or delete for good</span></button>` : '') + '</div>';
    return h;
  }
  // LinkedIn: Lakshya's agent on his and Thea's accounts (kestrel/linkedin). Dry run until someone says go live; never two senders.
  const LI_KIND = { reply: 'Reply read', callbook: 'Call link', qual1: 'Question 1', qual2: 'Question 2', qual3: 'Question 3', list: 'List',
    reminder: 'Call reminder', opener: 'Opener', won: 'Said yes', flag: 'Needs you', held: 'Held back', other_agent: "Lakshya's agent sent",
    send_failed: 'Send failed', blocked: 'LinkedIn pushed back', list_request: 'Wants the list', list_started: 'List started', rawlist_built: 'Leads found', demolist_ready: 'Demo list ready', list_failed: 'List failed', opener_skipped: 'Opener skipped', call_booked: 'Call booked' };
  const liKind = k => { const dry = k.startsWith('dry_'), b = dry ? k.slice(4) : k;
    return (/^FU\d$/.test(b) ? `Follow-up ${b.slice(2)}` : LI_KIND[b] || b.replace(/_/g, ' ')) + (dry ? ' (would send)' : ''); };
  function linkedinSection(li) {
    let h = `<div class="dh"><span>LinkedIn</span><span class="dsub">Lakshya's and Thea's accounts</span><span class="sp"></span>`;
    if (!li) return h + `</div><div class="dquiet">${gl('linkedin', 12)} Not set up yet. Ask Kestrel to set up the LinkedIn agent.</div>`;
    if (li.error) return h + `</div><div class="dwarn">${gl('warn', 13)}<span>${esc(li.error)}</span></div>`;
    h += `<button class="db sm" data-act="li" data-op="login">${gl('linkedin', 10)} Sign in</button>`
      + `<button class="db sm" data-act="li" data-op="${li.running ? 'stop' : 'start'}">${gl(li.running ? 'stop' : 'play', 10)} ${li.running ? 'Stop' : 'Start'}</button>`
      + (li.dry_run ? `<button class="db pri sm" data-act="li" data-op="live">Go live</button>` : `<button class="db sm" data-act="li" data-op="dry">Back to dry run</button>`) + '</div>';
    const now = Date.now() / 1000, seen = li.other_agent_last_seen || {};
    h += `<div class="dcard bkcard"><div class="bkrow">${gl(li.running ? 'pulse' : 'dot', 14)}<b>${li.running ? 'Running' : 'Stopped'}</b>`
      + `<span class="dpill ${li.dry_run ? 'st-draft' : 'st-sent'}">${li.dry_run ? 'dry run' : 'live'}</span><span class="sp"></span>`
      + `<span class="dmut">${li.last_cycle ? `Last check ${esc(String(li.last_cycle).slice(11, 16))} IST` : 'Never checked yet'}</span></div>`
      + `<div class="dmut bkline">${li.dry_run ? 'Reads both inboxes and decides, but sends nothing.' : 'Sends on LinkedIn.'}${li.doing ? ` Now: ${esc(li.doing)}` : ''}</div>`
      + (li.accounts || []).map(a => { const p = (li.per_account || {})[a] || {}, t = seen[a] || 0, busy = t && now - t < li.quiet_hours * 3600;
        return `<div class="drow">${gl(p.login ? 'check' : 'warn', 12)}<span><b>${esc(a)}</b> ${p.login ? 'signed in' : p.login === false ? 'not signed in' : 'not checked yet'}`
          + `${p.fu_queue ? ` <span class="dmut">${p.fu_queue} follow-ups queued</span>` : ''}</span>`
          + `<span class="dside">${busy ? `Lakshya's agent sent ${esc(agoS(t))}` : t ? "Lakshya's agent quiet" : ''}</span></div>`; }).join('')
      + `</div>`;
    const busyAny = Object.values(seen).some(t => t && now - t < li.quiet_hours * 3600);
    if (busyAny) h += `<div class="dwarn">${gl('warn', 13)}<span>Lakshya's own agent is still sending on these accounts. Kestrel stays in dry run until it has been quiet for ${li.quiet_hours}h, so nobody gets a message twice.</span></div>`;
    const c = li.compare || {};
    if (c.both || c.his_only || c.ours_only) h += `<div class="dquiet">${gl('list', 12)} Last 48h vs Lakshya's agent: ${c.both} the same · ${c.his_only} only his · ${c.ours_only} only Kestrel's <button class="dl" data-act="liAsk" data-q="Compare the LinkedIn dry run with Lakshya's agent and tell me where they differ.">Explain</button></div>`;
    const wins = li.wins || [];
    h += `<div class="dh"><span>Said yes</span><span class="dsub">${wins.length ? 'make them a client' : ''}</span></div>`;
    h += wins.length ? `<div class="dcard dchats">${wins.map(w => `<div class="drowwrap trow"><span class="cst">${gl('check', 12)}</span>`
        + `<span class="ct"><b>${esc(w.name)}</b> ${esc(w.brand || '')} <span class="dmut">via ${esc(w.account)}${w.email ? ` · ${esc(w.email)}` : ''}</span></span>`
        + `<button class="db sm pri" data-act="liAsk" data-q="${esc(`${w.name}${w.brand ? ` (${w.brand})` : ''} said yes on LinkedIn${w.email ? `, email ${w.email}` : ''}. They said: "${(w.said || '').slice(0, 200)}". Add them as a client and make their invoice and agreement. Ask me the price.`)}">Make client</button>`
        + `<button class="db sm" data-act="li" data-op="win_done" data-urn="${esc(w.urn)}">Done</button></div>`).join('')}</div>`
      : `<div class="dquiet">${gl('dot', 8)} Nobody waiting.</div>`;
    const flags = (li.flags || []).filter(f => f.kind !== 'other_agent' && f.kind !== 'won').slice(0, 12);
    h += `<div class="dh"><span>Needs you</span><span class="dsub">${flags.length ? 'replies only a person should answer' : ''}</span></div>`;
    h += flags.length ? `<div class="dcard">${flags.map(f => `<div class="drow${f.kind === 'send_failed' || f.kind === 'blocked' ? ' mut' : ''}">${gl(f.kind === 'held' || f.kind === 'blocked' || f.kind === 'send_failed' ? 'warn' : 'chat', 12)}`
        + `<span><b>${esc(f.name || f.account)}</b> <span class="dmut">${esc(liKind(f.kind))} · ${esc(f.account)}</span> ${esc((f.text || '').slice(0, 160))}${f.reason ? ` <span class="dmut">(${esc(f.reason)})</span>` : ''}</span>`
        + `<span class="dside">${esc(agoS(f.at))}</span></div>`).join('')}</div>`
      : `<div class="dquiet">${gl('check', 12)} Nothing needs you.</div>`;
    const L = li.lists || {}, review = L.review || [], building = (L.waiting || []).length;
    h += `<div class="dh"><span>Demo lists</span><span class="dsub">Reddit leads for people who said yes to a list${L.send ? '' : '. Kestrel makes them; you send them'}</span></div>`;
    if (building) h += `<div class="dquiet">${gl('pulse', 12)} ${building} being made: ${esc((L.waiting || []).map(w => w.brand || w.name).slice(0, 6).join(', '))}</div>`;
    h += review.length ? `<div class="dcard dchats">${review.map(f => `<div class="drowwrap trow"><span class="cst">${gl('sheet', 12)}</span>`
        + `<span class="ct"><b>${esc(f.file.replace(/\.xlsx$/, ''))}</b>${f.verdict ? ` <span class="dmut">${esc(f.verdict.slice(0, 140))}</span>` : ''}</span>`
        + `<button class="db sm" data-act="li" data-op="open_list" data-file="${esc(f.path)}">Open</button>`
        + `<button class="db sm pri" data-act="li" data-op="approve_list" data-file="${esc(f.file)}">${L.send ? 'Approve' : 'Done'}</button></div>`).join('')}</div>`
      : `<div class="dquiet">${gl('check', 12)} No lists waiting for a look.${(L.approved || []).length ? (L.send ? ` ${L.approved.length} approved, going out ${li.dry_run ? 'once live' : 'on the next check'}.` : ` ${L.approved.length} done.`) : ''}</div>`;
    const recent = (li.recent || []).slice(0, 15);
    h += `<div class="dh"><span>Recent</span><span class="dsub">last 3 days</span><span class="sp"></span><button class="dl" data-act="liAsk" data-q="What did the LinkedIn agent do today?">Ask Kestrel</button></div>`;
    h += recent.length ? `<div class="dcard">${recent.map(e => `<div class="drow${e.kind.startsWith('dry_') ? ' mut' : ''}">${gl('linkedin', 12)}<span><b>${esc(liKind(e.kind))}</b> ${esc(e.name || '')} <span class="dmut">${esc(e.account || '')}</span></span><span class="dside">${esc(agoS(e.at))}</span></div>`).join('')}</div>`
      : `<div class="dquiet">${gl('dot', 8)} Nothing yet.</div>`;
    return h;
  }
  // Backups: every Kestrel database copied every few minutes and once a day, outside Kestrel's own folders (backup.py).
  let backupInfo = null, backingUp = false;
  handlers.backups = m => { backupInfo = m.data || null; backingUp = false; if (m.error) backupInfo = { error: m.error }; if (view === 'home') renderDash(); };
  const mb = n => n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`;
  function backupsSection() {
    const b = backupInfo;
    let h = `<div class="dh"><span>Backups</span><span class="dsub">every database, kept safe in a separate folder</span><span class="sp"></span>`
      + `<button class="dl" data-act="revealBackups">${gl('folder', 12)} Show in Finder</button></div>`;
    if (!b) return h + `<div class="dquiet">${gl('safe', 12)} Checking…</div>`;
    if (b.error) return h + `<div class="dwarn">${gl('warn', 13)}<span>${esc(b.error)}</span></div>`;
    const last = b.last && b.last.at ? ago(b.last.at * 1000) : '';
    const problems = b.last ? [...(b.last.live.errors || []), ...((b.last.snapshot || {}).errors || [])] : [];
    h += `<div class="dcard bkcard"><div class="bkrow">${gl(b.ok ? 'check' : 'warn', 14)}<b>${b.ok ? `Backed up ${last === 'now' ? 'just now' : `${esc(last)} ago`}` : b.last ? 'The last backup had a problem' : 'No backup yet'}</b>`
      + `<span class="sp"></span><button class="db pri sm" data-act="backupNow"${backingUp ? ' disabled' : ''}>${backingUp ? 'Backing up…' : 'Back up now'}</button></div>`
      + `<div class="dmut bkline">A live copy of every database is refreshed every ${b.every_minutes} minutes when something changes (${mb(b.live_size || 0)}), plus one snapshot a day, kept for ${b.keep_days} days.</div>`
      + `<div class="dmut bkline">Clients, to-dos and activity · browser profiles · chats · invoices and agreements with their PDFs · billing details · sign-in and keys.</div>`
      + (problems.length ? `<div class="dwarn">${gl('warn', 13)}<span>${esc(problems.join(' · '))}</span></div>` : '') + `</div>`;
    h += `<div class="dh"><span>Daily snapshots</span><span class="dsub">${b.snapshots.length}</span></div>`;
    h += b.snapshots.length ? `<div class="dcard dchats">${b.snapshots.map(x => `<div class="drowwrap trow"><span class="cst">${gl('safe', 12)}</span><span class="ct"><b>${esc(x.date)}</b></span>`
        + `<span class="dmut cc">${mb(x.size)}</span>${x.errors && x.errors.length ? `<span class="dmut cq warn">problem</span>` : ''}</div>`).join('')}</div>`
        + `<div class="dquiet">${gl('safe', 12)} To restore one: quit Kestrel, then run <code>kestrel backups restore ${esc(b.snapshots[0].date)}</code> (or <code>live</code>). What's there now is set aside first.</div>`
      : `<div class="dquiet">${gl('safe', 12)} The first snapshot is made today.</div>`;
    h += `<div class="dquiet">${gl('folder', 12)} ${esc(b.dir)} (on this Mac only)</div>`;
    return h;
  }
  // Chats: every saved chat, newest first, with a search box.
  function chatsSection() {
    const items = histItems.filter(c => !chatQ || (c.title || '').toLowerCase().includes(chatQ.toLowerCase()) || (c.client || '').toLowerCase().includes(chatQ.toLowerCase()));
    let h = `<div class="dh"><span>Chats</span>${histItems.length ? `<span class="dsub">${histItems.length} saved</span>` : ''}<span class="sp"></span><button class="dl" data-act="newChat">${gl('plus', 12)} New chat</button></div>`;
    if (histItems.length > 6) h += `<input id="chatQ" class="dsearch" placeholder="Search chats…" value="${esc(chatQ)}" aria-label="Search chats">`;
    h += items.length ? `<div class="dcard dchats">${items.map(c => `<button class="crow${c.id === chatId ? ' cur' : ''}" data-act="openChat" data-chat="${esc(c.id)}" title="Open this chat">`
        + `${c.running ? `<span class="cst spin">${gl('spark', 12)}</span>` : `<span class="cst">${gl('chat', 12)}</span>`}`
        + `<span class="ct">${esc(c.title || 'Untitled')}</span>`
        + `${c.client ? `<span class="dmut cc">${esc(c.client)}</span>` : ''}${c.queued ? `<span class="dmut cq">${c.queued} queued</span>` : ''}`
        + `<span class="dside">${c.running ? 'working' : esc(ago(c.updated))}</span></button>`).join('')}</div>`
      : `<div class="dquiet">${gl('chat', 12)} ${histItems.length ? 'No chats match.' : 'No chats yet. Start one and it shows up here.'}</div>`;
    return h;
  }
  // ---- "Add sessions": paste the proxy list here; it goes from this panel to Kestrel, never through the chat
  const modal = document.getElementById('modal'), mprox = document.getElementById('mproxies'), mname = document.getElementById('mname');
  const merr = document.getElementById('merr'), mgo = document.getElementById('mgo'), mcount = document.getElementById('mcount');
  const proxyLines = () => mprox.value.split('\n').filter(l => l.trim() && !l.trim().startsWith('#')).length;
  function countModal() {
    const n = proxyLines();
    mcount.textContent = n ? `${n} ${n === 1 ? 'proxy' : 'proxies'} = ${plural(n, 'browser')}` : '';
    const base = mname.value.trim() || 'Browser';
    document.getElementById('mprev').textContent = `Named ${base} 1${n > 1 ? `, ${base} 2` : ''}${n > 2 ? ', …' : ''}`;
    mgo.disabled = !n || n > 100 || modalBusy;
    mgo.textContent = modalBusy ? 'Adding…' : n > 100 ? 'Max 100' : n ? `Add ${n} ${n === 1 ? 'proxy' : 'proxies'}` : 'Add';
  }
  function openAdd(c) {
    modalCid = c.id; modalBusy = false;
    document.getElementById('mtitle').textContent = `Add proxies for ${c.name}`;
    document.getElementById('mdesc').textContent = `Paste proxies, one per line. Each proxy gets its own browser.`;
    mprox.value = ''; mname.value = c.name; merr.hidden = true;
    modal.hidden = false; countModal(); mprox.focus();
  }
  const closeModal = () => { if (!modalBusy) { modal.hidden = true; modalCid = null; } };
  mprox.addEventListener('input', () => { merr.hidden = true; countModal(); });
  mname.addEventListener('input', countModal);
  modal.addEventListener('click', e => { if (e.target === modal || e.target.closest('[data-m="close"]')) closeModal(); });
  modal.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); closeModal(); } });
  mgo.onclick = () => {
    if (mgo.disabled || modalCid == null) return;
    modalBusy = true; countModal();
    vscode.postMessage({ type: 'bulkSessions', cid: modalCid, proxies: mprox.value, name: `${mname.value.trim() || 'Browser'} {n}`, proxy_name: '' });
  };
  handlers.bulkResult = m => {
    modalBusy = false;
    if (m.ok) {
      const c = dashData && dashData.clients.find(x => x.id === modalCid);
      dashFlash = `Added ${plural(m.created, 'browser')}${c ? ` to ${c.name}` : ''}.`;
      if (c) openCards.add(c.id);
      modal.hidden = true; modalCid = null; renderDash();
      setTimeout(() => { dashFlash = ''; if (view === 'home') renderDash(); }, 6000);
    } else { merr.textContent = m.error; merr.hidden = false; countModal(); }
  };
  dash.addEventListener('click', e => {
    const b = e.target.closest('[data-act]'); if (!b || b.disabled) return;
    const c = dashData && dashData.clients.find(x => x.id === Number(b.dataset.cid));
    const act = b.dataset.act;
    if (act === 'toggle' && c) { openCards.has(c.id) ? openCards.delete(c.id) : openCards.add(c.id); renderDash(); }
    else if (act === 'add' && c) openAdd(c);
    else if ((act === 'run' || act === 'chat' || act === 'setup') && c) {
      pickClient(c.id); setView('agent');
      // the request is typed for you, not sent: you see what Claude will be asked and press Enter
      const ask = { run: `Start all of ${c.name}'s browsers and find people for them.`,
        setup: `Here is what ${c.name} sells (their website): ` }[act];
      if (ask) { input.value = ask; input.dispatchEvent(new Event('input')); input.setSelectionRange(input.value.length, input.value.length); }
    }
    else if (act === 'newClient') { setView('agent'); input.value = '/client new '; input.focus(); input.dispatchEvent(new Event('input')); }
    else if (act === 'openApp') vscode.postMessage({ type: 'openApp' });
    else if (act === 'openDoc') vscode.postMessage({ type: 'openDocument', id: Number(b.dataset.doc) });
    else if (act === 'newDoc') {
      const who = b.dataset.client ? `${b.dataset.client}` : '';
      setView('agent'); input.value = `Make ${b.dataset.kind === 'agreement' ? 'an agreement with' : 'an invoice for'} ${who}${who ? ': ' : ''}`;
      input.focus(); input.dispatchEvent(new Event('input')); input.setSelectionRange(input.value.length, input.value.length);
    }
    else if (act === 'section') goSection(b.dataset.sec);
    else if (act === 'docFolder') { docFolder = b.dataset.folder || null; docKind = 'all'; vscode.postMessage({ type: 'documents' }); renderDash(); dash.scrollTop = 0; }
    else if (act === 'docKind') { docKind = b.dataset.kind; renderDash(); }
    else if (act === 'backupNow') { backingUp = true; renderDash(); vscode.postMessage({ type: 'backupNow' }); }
    else if (act === 'revealBackups') vscode.postMessage({ type: 'revealBackups' });
    else if (act === 'trash') vscode.postMessage({ type: 'trashAction', op: b.dataset.op, id: Number(b.dataset.doc) });
    else if (act === 'deleteDoc') vscode.postMessage({ type: 'deleteDocument', id: Number(b.dataset.doc) });
    else if (act === 'renameDoc') vscode.postMessage({ type: 'renameDocument', id: Number(b.dataset.doc) });
    else if (act === 'revealDocs') vscode.postMessage({ type: 'revealDocument', id: Number(b.dataset.doc) });
    else if (act === 'openChat') { vscode.postMessage({ type: 'open', id: b.dataset.chat }); setView('agent'); }
    else if (act === 'allChats') { setView('agent'); openHist(); }
    else if (act === 'newChat') { vscode.postMessage({ type: 'new' }); setView('agent'); input.focus(); }
    else if (act === 'sheet' && c) vscode.postMessage({ type: 'openSheet', name: c.name, url: c.sheet_url });
    else if (act === 'contact' && c) vscode.postMessage({ type: 'clientContact', cid: c.id });
    else if (act === 'email' && c) vscode.postMessage({ type: 'clientEmail', cid: c.id });
    else if (act === 'todoGroup') { const g = b.dataset.g; if (b.getAttribute('aria-expanded') === 'true') { todoOpen.delete(g); todoShut.add(g); } else { todoShut.delete(g); todoOpen.add(g); } renderDash(); }
    else if (act === 'todoAdd') { todoAdding = true; renderDash(); const i = document.getElementById('todoNew'); if (i) i.focus(); }
    else if (act === 'todoSave') { const i = document.getElementById('todoNew'); const title = i ? i.value.trim() : ''; if (title) { vscode.postMessage({ type: 'todo', op: 'add', title }); todoAdding = false; } }
    else if (act === 'todoTick') {
      const t = (dashData.todos || []).find(x => x.id === Number(b.dataset.tid));
      if (t) { t.state = t.state === 'done' ? 'due' : 'done'; renderDash(); vscode.postMessage({ type: 'todo', op: t.state === 'done' ? 'done' : 'undo', id: t.id }); }
    }
    else if (act === 'todoRun') { pickClient(null); setView('agent'); input.value = "Go through today's to-do list."; input.dispatchEvent(new Event('input')); }
    else if (act === 'liAsk') { pickClient(null); setView('agent'); input.value = b.dataset.q; input.dispatchEvent(new Event('input')); input.focus(); }
    else if (act === 'li') vscode.postMessage({ type: 'linkedin', op: b.dataset.op, urn: b.dataset.urn || '', file: b.dataset.file || '' });
  });
  dash.addEventListener('keydown', e => { if (e.target.id === 'todoNew' && e.key === 'Enter') { e.preventDefault(); dash.querySelector('[data-act="todoSave"]').click(); } if (e.target.id === 'todoNew' && e.key === 'Escape') { todoAdding = false; renderDash(); } });
  handlers.dashboard = m => {
    if (m.error) dashErr = m.error; else { dashData = m.data; dashErr = ''; }
    if (view === 'home' && section === 'documents') vscode.postMessage({ type: 'documents' });
    if (view === 'home' && section === 'backups' && !backingUp) vscode.postMessage({ type: 'backups' });
    if (view === 'home' && !(document.activeElement && document.activeElement.id === 'chatQ')) renderDash(); // don't steal the search box mid-typing
  };
  dash.addEventListener('input', e => { if (e.target.id !== 'chatQ') return; chatQ = e.target.value; const pos = e.target.selectionStart; renderDash(); const q = document.getElementById('chatQ'); if (q) { q.focus(); q.setSelectionRange(pos, pos); } });
  const onActivity = handlers.activity;
  handlers.activity = m => { onActivity(m); if (view === 'home' && dashData) renderDash(); };

  // slash commands: actions run at once; prompts drop a starter into the box
  const COMMANDS = [
    ['new', 'Start a new chat in a new tab', () => vscode.postMessage({ type: 'newTab' })],
    ['history', 'Open chat history', () => setTimeout(openHist)],
    ['model', 'Switch model', () => setTimeout(openModelMenu)],
    ['home', 'Open the dashboard', () => setView('home')],
    ['client', 'Pick the client this chat works for', () => { input.value = '/client '; input.focus(); slashIdx = 0; renderSlashFor(input.value); }],
    ['drafts', 'Mode: drafts only', () => setMode('drafts')],
    ['plan', 'Mode: plan first', () => setMode('plan')],
    ['sends', 'Mode: sends on (live)', () => setMode('sends')],
    ['web', 'Turn web browsing on or off', toggleWeb],
    ['attach', 'Upload files from your computer', () => vscode.postMessage({ type: 'pickFiles' })],
    ['context', 'Add a file or selection as context', () => vscode.postMessage({ type: 'pickContext' })],
    ['status', 'Is my profile ready to run the agent?', 'Check my Kestrel profile status and tell me whether the agent can run.'],
    ['feed', "What's hot in a subreddit", "What's hot in r/"],
    ['draft', 'Read a thread and draft a reply', 'Read this thread and draft a reply: '],
    ['dm', 'Draft a DM to someone', 'Draft a DM to u/'],
    ['leads', 'Find people to reach out to', 'Find people on Reddit to reach out to for '],
    ['stop', 'Stop the current run', () => vscode.postMessage({ type: 'stop' })],
  ];
  let slashIdx = 0, slashList = [];
  // slashList rows: [key, description, action, label shown instead of /key]
  function showSlash(title, rows) {
    slashList = rows;
    if (!slashList.length) return closePops();
    slashIdx = Math.min(slashIdx, slashList.length - 1);
    openPop(slashMenu, `<div class="ph">${title}</div>` + slashList.map(([n, d, f, label, on], i) => `<div class="pi${i === slashIdx ? ' hot' : ''}${on ? ' sel' : ''}" data-cmd="${esc(n)}">
      <span class="sn">${esc(label || '/' + n)}</span><span class="sd">${esc(d)}</span>${typeof f === 'string' ? '<span class="pk">prompt</span>' : ''}${on ? gl('check', 14) : ''}</div>`).join(''));
    slashMenu.querySelector('.hot')?.scrollIntoView({ block: 'nearest' });
  }
  function renderSlash(q) {
    showSlash('Commands', COMMANDS.filter(([n, d]) => n.startsWith(q) || (q.length > 1 && d.toLowerCase().includes(q))));
  }
  // "+ New client" / "/client new Acme": made in the Kestrel app, then this chat works for it (owners and admins only)
  function createClient(name) { closePops(); input.value = ''; input.focus(); vscode.postMessage({ type: 'createClient', name }); }
  const createRow = name => [`client:new:${name}`, 'Add it in Kestrel and work for it', () => createClient(name), `+ Create client “${name}”`];
  const newRow = () => ['client:new', 'Add a client and work for it', () => { input.value = '/client new '; input.focus(); slashIdx = 0; renderSlashFor(input.value); }, '+ New client'];
  function renderClientSlash(q) {
    const nm = q.match(/^new(?:\s+(.*))?$/i);
    if (nm) {
      const name = (nm[1] || '').trim().slice(0, 80);
      if (!name) { slashList = []; return openPop(slashMenu, `<div class="ph">New client</div><div class="mf">Type the client's name, then press Enter.</div>`); }
      return showSlash('New client', [createRow(name)]);
    }
    const cur = chatClient ? chatClient.id : null, t = q.trim();
    const hits = clientsList.length ? clientMatches(q) : [];
    const rows = hits.map(c => [`client:${c.id ?? 'all'}`,
      c.id ? 'Only this client' : 'Every client', () => pickClient(c.id), `/client ${c.name}`, c.id === cur]);
    rows.push(t && !hits.length ? createRow(t) : newRow()); // nothing matches what they typed: offer to make it
    showSlash(clientsList.length ? 'Client · this chat works for' : 'Client · no clients yet', rows);
  }
  // what the box holds decides the menu: "/cl" lists commands, "/client ac" lists clients
  function renderSlashFor(v) {
    const c = v.match(/^\/client\s(.*)$/i);
    if (c) return renderClientSlash(c[1]);
    const m = v.match(/^\/(\w*)$/);
    if (m) renderSlash(m[1].toLowerCase()); else if (!slashMenu.hidden) closePops();
  }
  function choose(cmd) {
    const c = slashList.find(x => x[0] === cmd) || COMMANDS.find(x => x[0] === cmd); if (!c) return false;
    closePops();
    if (typeof c[2] === 'string') { input.value = c[2]; input.focus(); input.setSelectionRange(input.value.length, input.value.length); }
    else { input.value = ''; c[2](); }
    input.dispatchEvent(new Event('input'));
    return true;
  }
  function runSlash(t) {
    const c = t.match(/^\/client(?:\s+(.*))?$/i);
    const nw = c && c[1] && c[1].match(/^new\s+(.+)$/i);
    if (nw) { createClient(nw[1].trim().slice(0, 80)); return true; }
    if (c) { // "/client acme" + Enter: pick it when exactly one client matches; otherwise show the list to choose from
      const hits = c[1] ? clientMatches(c[1]) : [];
      if (hits.length === 1) { input.value = ''; pickClient(hits[0].id); return true; }
      input.value = '/client ' + (c[1] || ''); slashIdx = 0; renderClientSlash(c[1] || ''); input.focus();
      return true;
    }
    return /^\/\w+$/.test(t) && choose(t.slice(1).toLowerCase());
  }
  document.getElementById('slash').onclick = e => {
    e.stopPropagation();
    if (!slashMenu.hidden) return closePops();
    input.value = '/'; input.focus(); slashIdx = 0; renderSlash('');
  };
  slashMenu.addEventListener('click', e => { const it = e.target.closest('[data-cmd]'); if (it) choose(it.dataset.cmd); });
  input.addEventListener('input', () => renderSlashFor(input.value));
  document.addEventListener('keydown', e => {
    if (slashMenu.hidden) { if (e.key === 'Escape' && pops.some(p => !p.hidden)) { e.preventDefault(); e.stopPropagation(); closePops(); } return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault(); e.stopPropagation();
      slashIdx = (slashIdx + (e.key === 'ArrowDown' ? 1 : slashList.length - 1)) % slashList.length;
      renderSlashFor(input.value);
    } else if ((e.key === 'Enter' && !e.shiftKey) || (e.key === 'Tab' && !e.shiftKey)) {
      e.preventDefault(); e.stopPropagation(); if (slashList[slashIdx]) choose(slashList[slashIdx][0]);
    } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closePops(); }
  }, true);
  renderAtts();

  showEmpty();
  setView((vscode.getState() || {}).view === 'home' ? 'home' : 'agent');
  vscode.postMessage({ type: 'ready' });
})();
