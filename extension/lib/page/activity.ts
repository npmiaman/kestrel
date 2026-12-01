// Live team activity on every Reddit page in a Kestrel browser: what this session and every other session is doing right now,
// what the team has just done, and badges on posts and people the team already handled, so nobody does the same work twice.
//
// The data comes from the Kestrel session (Python), which reads the team's shared memory and posts it into the page with
// window.postMessage({ __kestrelActivity }). A page script could post the same shape, so everything here is written as text
// (never as HTML) and only ever shown: nothing is acted on.

export type ActivityEvent = {
  id: number; kind: string; target: string; subreddit?: string; title?: string; url?: string; status: string;
  profile?: string | null; profile_id?: number | null; client?: string | null; at: number; updated: number;
};
export type Working = { profile_id: number; profile: string | null; client: string | null; doing: string; url?: string; updated: number };
export type Activity = { me: number | null; doing: string; working: Working[]; events: ActivityEvent[]; at: number };

const KIND_PAST: Record<string, string> = { dm: 'DMed', lead: 'queued', reply: 'replied to', comment: 'commented on', upvote: 'upvoted', post: 'posted' };
const KIND_NOW: Record<string, string> = { dm: 'DMing', lead: 'queuing', reply: 'replying to', comment: 'commenting on', upvote: 'upvoting', post: 'posting' };
const PEOPLE = new Set(['dm', 'lead', 'reply']);
const THREADS = new Set(['comment', 'upvote']);

/** The server's normalised target for a person or a thread, so the page's links match it. */
export const normUser = (u: string) => u.trim().toLowerCase().replace(/^\/?(u|user)\//, '').replace(/\/$/, '');
export const normThread = (u: string) => (u.trim().toLowerCase().split('#')[0] ?? '').split('?')[0]!.replace(/^https?:\/\/[^/]+/, '').replace(/\/+$/, '');

export function ago(t: number, now = Date.now() / 1000): string {
  const s = Math.max(0, Math.round(now - t));
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

/** One line for an event: "acme-2 DMed u/foo · r/saas · 3m ago" (or "is DMing" while it's only claimed). */
export function describe(e: ActivityEvent, now?: number): string {
  const who = e.profile || 'An account';
  const what = PEOPLE.has(e.kind) ? `u/${e.target}` : e.kind === 'post' ? `"${(e.title || e.target).slice(0, 60)}"` : (e.title ? `"${e.title.slice(0, 60)}"` : 'a thread');
  const verb = e.status === 'claimed' ? `is ${KIND_NOW[e.kind] ?? e.kind}` : e.status === 'failed' ? `couldn't ${e.kind === 'dm' ? 'DM' : e.kind}` : (KIND_PAST[e.kind] ?? e.kind);
  return [`${who} ${verb} ${what}`, e.subreddit ? `r/${e.subreddit}` : '', ago(e.updated || e.at, now)].filter(Boolean).join(' · ');
}

/** Is this payload the shape we expect? (Anything else is ignored.) */
export function valid(d: any): d is Activity {
  return !!d && typeof d === 'object' && Array.isArray(d.working) && Array.isArray(d.events) && typeof (d.doing ?? '') === 'string';
}

/** Which of the team's actions touch these people and threads: the newest one wins. `handled` excludes failures. */
export function matches(events: ActivityEvent[], users: string[], threads: string[]) {
  const live = events.filter((e) => e.status === 'claimed' || e.status === 'done' || e.status === 'blocked');
  const byUser = new Map<string, ActivityEvent>(), byThread = new Map<string, ActivityEvent>();
  for (const e of [...live].sort((a, b) => a.updated - b.updated)) {
    if (PEOPLE.has(e.kind)) byUser.set(normUser(e.target), e);
    else if (THREADS.has(e.kind)) byThread.set(normThread(e.target), e);
  }
  return {
    users: users.map((u) => [u, byUser.get(normUser(u))] as const).filter(([, e]) => e) as [string, ActivityEvent][],
    threads: threads.map((t) => [t, byThread.get(normThread(t))] as const).filter(([, e]) => e) as [string, ActivityEvent][],
  };
}

const ICON: Record<string, string> = {
  dot: '<circle cx="8" cy="8" r="3.2" fill="currentColor" stroke="none"/>',
  dm: '<rect x="2" y="3.5" width="12" height="9" rx="1"/><path d="M2.5 4.5L8 9l5.5-4.5"/>',
  reply: '<path d="M6.5 4L3 7.5 6.5 11"/><path d="M3 7.5h6.5A3.5 3.5 0 0 1 13 11v1.5"/>',
  comment: '<path d="M2.5 3.5h11v7.5H7l-3 2.5v-2.5H2.5z"/>',
  upvote: '<path d="M8 13V3.5M4 7.5L8 3.5l4 4"/>',
  post: '<path d="M4 2.5h5.5L12 5v8.5H4z"/><path d="M9.5 2.5V5H12"/>',
  lead: '<circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2.5"/>',
  k: '<path fill="currentColor" stroke="none" d="M3 1h2v14H3zM5 7h2v2H5zM7 5h2v2H7zM7 9h2v2H7zM9 3h2v2H9zM9 11h2v2H9zM11 1h2v2h-2zM11 13h2v2h-2z"/>',
  chev: '<path d="M4.5 6.5L8 10l3.5-3.5"/>',
};
function icon(k: string, n = 13): SVGSVGElement {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('width', String(n)); s.setAttribute('height', String(n)); s.setAttribute('aria-hidden', 'true');
  s.setAttribute('fill', 'none'); s.setAttribute('stroke', 'currentColor'); s.setAttribute('stroke-width', '1.4'); s.setAttribute('stroke-linecap', 'round'); s.setAttribute('stroke-linejoin', 'round');
  s.innerHTML = ICON[k] ?? ICON.lead ?? ''; // our own constant markup, never page data
  return s;
}
function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls?: string, text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

const CSS = `
:host{all:initial;--n:#1C274C;--n2:#2b3a66;--w:#fff;--m:#b9c2dc;--ok:#34d399;--busy:#fbbf24;--bad:#f87171}
.box{position:fixed;left:16px;bottom:16px;z-index:2147483646;font:12.5px/1.35 system-ui,sans-serif;color:var(--w)}
.pill{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:7px;background:var(--n);padding:7px 12px;border-radius:999px;box-shadow:0 4px 14px rgba(0,0,0,.3)}
.pill:focus-visible{outline:2px solid #fde68a;outline-offset:2px}
.live{color:var(--ok)}.busy .live{color:var(--busy);animation:pulse 1.4s ease-in-out infinite}
@keyframes pulse{50%{opacity:.35}}
.card{margin-bottom:8px;width:340px;max-height:min(460px,70vh);overflow:auto;background:var(--n);border-radius:14px;box-shadow:0 10px 30px rgba(0,0,0,.35);padding:10px 12px}
.card[hidden]{display:none}
h4{all:unset;display:block;margin:10px 0 4px;font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:var(--m)}
h4:first-child{margin-top:2px}
.row{display:flex;gap:7px;align-items:flex-start;padding:3px 0}.row svg{flex-shrink:0;margin-top:2px;color:var(--m)}
.row.me svg{color:var(--busy)}.row.warn{color:#fde68a}.row.warn svg{color:#fde68a}
.mut{color:var(--m)}
.chev{transition:transform .15s}.open .chev{transform:rotate(180deg)}
`;

/** The live panel: a pill (collapsed) that opens into what's happening now, what's on this page, and what the team just did. */
export class ActivityPanel {
  private host?: HTMLElement;
  private root?: ShadowRoot;
  private card?: HTMLElement;
  private pill?: HTMLButtonElement;
  data: Activity | null = null;
  open = false;

  mount() {
    if (this.host) return;
    this.host = document.createElement('kestrel-activity');
    this.root = this.host.attachShadow({ mode: 'closed' });
    const style = el('style'); style.textContent = CSS;
    const box = el('div', 'box');
    this.card = el('div', 'card'); this.card.hidden = true; this.card.setAttribute('role', 'region'); this.card.setAttribute('aria-label', 'Team activity');
    this.pill = el('button', 'pill') as HTMLButtonElement; this.pill.type = 'button';
    this.pill.addEventListener('click', () => { this.open = !this.open; this.render(); });
    box.append(this.card, this.pill);
    this.root.append(style, box);
    document.documentElement.append(this.host);
    this.render();
  }

  unmount() { this.host?.remove(); this.host = undefined; }

  update(d: Activity) { this.data = d; this.render(); }

  /** People and threads visible on this page, read from Reddit's own elements. */
  pageTargets(): { users: string[]; threads: string[] } {
    const users = new Set<string>(), threads = new Set<string>();
    for (const p of Array.from(document.querySelectorAll('shreddit-post'))) {
      const a = p.getAttribute('author'); if (a) users.add(a);
      const l = p.getAttribute('permalink'); if (l) threads.add(l);
    }
    for (const c of Array.from(document.querySelectorAll('shreddit-comment'))) { const a = c.getAttribute('author'); if (a) users.add(a); }
    const m = location.pathname.match(/^\/(?:u|user)\/([^/]+)/i); if (m?.[1]) users.add(m[1]);
    const t = location.pathname.match(/^\/r\/[^/]+\/comments\/[^/]+/i); if (t) threads.add(t[0]);
    return { users: [...users], threads: [...threads] };
  }

  render() {
    if (!this.pill || !this.card) return;
    const d = this.data, now = Date.now() / 1000;
    const others = (d?.working ?? []).filter((w) => w.profile_id !== d?.me);
    const busy = !!d?.doing || others.length > 0;
    this.pill.replaceChildren(icon('dot', 9), el('span', '', d ? (busy ? `Team live · ${others.length + (d.doing ? 1 : 0)} working` : 'Team live · idle') : 'Team live'), icon('chev', 11));
    this.pill.querySelector('svg')?.classList.add('live');
    this.pill.querySelector('svg:last-child')?.classList.add('chev');
    this.pill.classList.toggle('busy', busy);
    this.pill.parentElement?.classList.toggle('open', this.open);
    this.pill.setAttribute('aria-expanded', String(this.open));
    this.card.hidden = !this.open;
    if (!this.open) return;
    const rows: HTMLElement[] = [];
    const row = (k: string, text: string, cls = '') => { const r = el('div', 'row ' + cls); r.append(icon(k), el('span', '', text)); rows.push(r); };
    const head = (t: string) => rows.push(el('h4', '', t));
    if (!d) { row('k', 'Waiting for the team\'s activity…', 'mut'); this.card.replaceChildren(...rows); return; }
    head('Now');
    if (d.doing) row('k', `This session: ${d.doing}`, 'me');
    for (const w of others) row('dot', `${w.profile || 'An account'}${w.client ? ` (${w.client})` : ''}: ${w.doing}`);
    if (!d.doing && !others.length) row('dot', 'Nobody is working right now.', 'mut');
    const { users, threads } = this.pageTargets();
    const m = matches(d.events, users, threads);
    if (m.users.length || m.threads.length) {
      head('Already handled on this page');
      for (const [, e] of m.threads) row(e.kind, describe(e, now), 'warn');
      for (const [, e] of m.users) row(e.kind, describe(e, now), 'warn');
    }
    head('Recent');
    const recent = d.events.slice(0, 10);
    if (!recent.length) row('dot', 'Nothing in the last 24 hours.', 'mut');
    for (const e of recent) row(e.kind, describe(e, now), e.status === 'failed' ? 'mut' : '');
    this.card.replaceChildren(...rows);
  }
}

/** Small "Team: DMed by acme-2 · 3h ago" badges on the posts and comments the team already handled. */
export function decorate(events: ActivityEvent[], now = Date.now() / 1000): number {
  let n = 0;
  const put = (anchor: Element, e: ActivityEvent, slot: string | null) => {
    const prev = anchor.parentElement?.querySelector(`kestrel-mark[data-for="${e.id}"]`);
    if (prev) return;
    const mark = document.createElement('kestrel-mark');
    mark.setAttribute('data-for', String(e.id));
    mark.setAttribute('data-kind', e.kind);
    if (slot) mark.setAttribute('slot', slot);
    const sr = mark.attachShadow({ mode: 'closed' });
    const st = el('style'); st.textContent = ':host{display:inline-flex}.b{display:inline-flex;align-items:center;gap:5px;margin:2px 6px;padding:2px 8px;border-radius:999px;background:#1C274C;color:#fde68a;font:600 11px/1.4 system-ui,sans-serif}';
    const b = el('span', 'b'); b.append(icon(e.kind, 11), el('span', '', `Team: ${describe(e, now)}`));
    sr.append(st, b);
    anchor.after(mark);
    n++;
  };
  const posts = Array.from(document.querySelectorAll('shreddit-post'));
  const comments = Array.from(document.querySelectorAll('shreddit-comment'));
  const m = matches(events, [...posts, ...comments].map((x) => x.getAttribute('author') || ''), posts.map((p) => p.getAttribute('permalink') || ''));
  const threadHit = new Map(m.threads.map(([t, e]) => [normThread(t), e]));
  const userHit = new Map(m.users.map(([u, e]) => [normUser(u), e]));
  for (const p of posts) {
    const title = p.querySelector('[slot="title"]');
    const e = threadHit.get(normThread(p.getAttribute('permalink') || '')) || userHit.get(normUser(p.getAttribute('author') || ''));
    if (e && title) put(title, e, title.getAttribute('slot'));
  }
  for (const c of comments) {
    const body = c.querySelector('[slot="comment"]');
    const e = userHit.get(normUser(c.getAttribute('author') || ''));
    if (e && body) put(body, e, null);
  }
  return n;
}

/** Wire it up: listen for the session's posts, keep the panel current, and badge new posts as Reddit loads them. */
export function startActivity(panel: ActivityPanel, active: () => boolean = () => true) {
  panel.mount();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const again = () => { clearTimeout(timer); timer = setTimeout(() => { if (panel.data && active()) { decorate(panel.data.events); panel.render(); } }, 700); };
  window.addEventListener('message', (e) => {
    if (!active() || e.source !== window || !e.data || !valid(e.data.__kestrelActivity)) return;
    panel.update(e.data.__kestrelActivity);
    again();
  });
  new MutationObserver(again).observe(document.documentElement, { childList: true, subtree: true });
  setInterval(() => panel.render(), 30_000); // "3m ago" keeps moving even when nothing new arrives
}
