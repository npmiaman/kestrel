// How every Kestrel MCP tool is shown in the panel, and which calls are LIVE (they act on Reddit).
// One catalog for the webview (window.KestrelTools) and for node tests (module.exports). tests/test_vscode_tools.py fails if this
// list and the tools `kestrel mcp` registers ever drift apart, so a new server tool can't ship as an anonymous grey card.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.KestrelTools = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  const n = x => (x == null ? '' : String(x));
  const who = i => (i.username ? `u/${String(i.username).replace(/^u\//, '')}` : '');
  const prof = i => (i.id != null ? `profile ${i.id}` : 'profile');
  const count = (a, w) => `${(a || []).length} ${w}${(a || []).length === 1 ? '' : 's'}`;

  // Line icons (16px, currentColor). Never emoji: they render differently everywhere and clash with the panel.
  const KP = 'M3 1h2v14H3zM5 7h2v2H5zM7 5h2v2H7zM7 9h2v2H7zM9 3h2v2H9zM9 11h2v2H9zM11 1h2v2h-2zM11 13h2v2h-2z';
  const P = {
    book: '<path d="M8 4.2C6.8 3.4 5 3 2.5 3v9.5c2.5 0 4.3.4 5.5 1.2 1.2-.8 3-1.2 5.5-1.2V3C11 3 9.2 3.4 8 4.2zM8 4.2v9.5"/>',
    user: '<circle cx="8" cy="5.5" r="2.5"/><path d="M3 13.5c.8-2.6 2.7-4 5-4s4.2 1.4 5 4"/>',
    users: '<circle cx="6" cy="6" r="2.2"/><path d="M2 13c.6-2.2 2.1-3.4 4-3.4s3.4 1.2 4 3.4"/><circle cx="11" cy="5.5" r="1.8"/><path d="M10.6 9.1c1.6.1 2.8 1.1 3.4 3"/>',
    plus: '<path d="M8 3v10M3 8h10"/>',
    play: '<path d="M5 3.5l7.5 4.5L5 12.5z"/>',
    stop: '<rect x="4" y="4" width="8" height="8" rx="1"/>',
    puzzle: '<path d="M3 4.5h3a2 2 0 1 1 4 0h3v3a2 2 0 1 1 0 4V14H3z"/>',
    shield: '<path d="M8 2l5 2v4c0 3-2.2 5-5 6-2.8-1-5-3-5-6V4z"/>',
    globe: '<circle cx="8" cy="8" r="5.5"/><path d="M2.5 8h11M8 2.5c-2 2-2 9 0 11M8 2.5c2 2 2 9 0 11"/>',
    gauge: '<path d="M2.5 11.5a5.5 5.5 0 1 1 11 0"/><path d="M8 11.5l2.5-3.5"/>',
    pulse: '<path d="M1.5 8h3l1.5-4 3 8 1.5-4h4"/>',
    clock: '<circle cx="8" cy="8" r="5.5"/><path d="M8 5v3l2 1.5"/>',
    wrench: '<path d="M10.5 2.5a3 3 0 0 0-2.8 4L3 11.2 4.8 13l4.7-4.7a3 3 0 0 0 4-2.8l-1.8 1.8-1.8-.4-.4-1.8z"/>',
    search: '<circle cx="7" cy="7" r="4"/><path d="M10 10l3.5 3.5"/>',
    box: '<path d="M2.5 5L8 2.5 13.5 5v6L8 13.5 2.5 11z"/><path d="M2.5 5L8 7.5 13.5 5M8 7.5v6"/>',
    linkedin: '<rect x="2.5" y="2.5" width="11" height="11" rx="2"/><path d="M5.5 7.2V11M5.5 5.2v.1M8 11V7.2M8 9c0-1.1.8-1.8 1.8-1.8s1.7.7 1.7 1.8v2"/>',
    list: '<path d="M5.5 4.5h8M5.5 8h8M5.5 11.5h8M2.5 4.5h.5M2.5 8h.5M2.5 11.5h.5"/>',
    sheet: '<rect x="2.5" y="2.5" width="11" height="11" rx="1"/><path d="M2.5 6h11M2.5 9.5h11M6.5 6v7.5"/>',
    sliders: '<path d="M3 4.5h10M3 8h10M3 11.5h10"/><path d="M6 3.5v2M10 7v2M5 10.5v2"/>',
    layers: '<path d="M8 2.5l5.5 3L8 8.5 2.5 5.5z"/><path d="M2.5 8.5L8 11.5l5.5-3M2.5 11L8 14l5.5-3"/>',
    inbox: '<path d="M2.5 9.5l1.8-6h7.4l1.8 6v3.5h-11z"/><path d="M2.5 9.5h3.2l.8 1.5h3l.8-1.5h3.2"/>',
    pencil: '<path d="M3 13l.9-3.4 6.6-6.6 2.5 2.5-6.6 6.6z"/><path d="M9.3 4.2l2.5 2.5"/>',
    check: '<path d="M3.5 8.5l3 3 6-7"/>',
    ban: '<circle cx="8" cy="8" r="5.5"/><path d="M4.2 11.8l7.6-7.6"/>',
    target: '<circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2.5"/>',
    chat: '<path d="M2.5 3.5h11v7.5H7l-3 2.5v-2.5H2.5z"/>',
    thread: '<path d="M2.5 3.5h11v7.5H7l-3 2.5v-2.5H2.5z"/><path d="M5 6.3h6M5 8.5h4"/>',
    mail: '<rect x="2" y="3.5" width="12" height="9" rx="1"/><path d="M2.5 4.5L8 9l5.5-4.5"/>',
    bulb: '<path d="M6 12.5h4M6.5 14h3"/><path d="M5.5 10.5c-1.2-1-2-2.3-2-3.8a4.5 4.5 0 0 1 9 0c0 1.5-.8 2.8-2 3.8z"/>',
    reply: '<path d="M6.5 4L3 7.5 6.5 11"/><path d="M3 7.5h6.5A3.5 3.5 0 0 1 13 11v1.5"/>',
    send: '<path d="M2.5 7.6l11-5.1-5.1 11-1.6-4.3z"/><path d="M6.8 9.2l6.7-6.7"/>',
    file: '<path d="M4 2.5h5.5L12 5v8.5H4z"/><path d="M9.5 2.5V5H12M6 8h4M6 10.5h4"/>',
    card: '<rect x="2" y="3.5" width="12" height="9" rx="1"/><circle cx="5.8" cy="7.3" r="1.4"/><path d="M3.8 10.6c.4-1 1.1-1.5 2-1.5s1.6.5 2 1.5M9.5 6.5h3M9.5 9h2"/>',
    news: '<rect x="2.5" y="3" width="11" height="10" rx="1"/><path d="M5 5.5h6M5 8h6M5 10.5h3.5"/>',
    camera: '<path d="M2.5 5h2.5l1-1.5h4l1 1.5h2.5v7.5h-11z"/><circle cx="8" cy="8.5" r="2.2"/>',
    briefcase: '<rect x="2" y="5" width="12" height="8" rx="1"/><path d="M5.5 5V3.5h5V5M2 8.5h12"/>',
    clipboard: '<rect x="3.5" y="3" width="9" height="11" rx="1"/><path d="M6 3V2h4v1M5.5 7h5M5.5 9.5h5M5.5 12h3"/>',
    k: `<path fill="currentColor" stroke="none" d="${KP}"/>`,
  };
  const icon = k => `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[k] || P.wrench}</svg>`;

  // name: [icon, title(input), kind, arg(input)]
  //   kind: read (looks, changes nothing) | write (changes Kestrel's own state/queue, nothing leaves) | live (acts on Reddit)
  //         proxy (network identity) | fleet (several profiles) | setup (profile / extension lifecycle)
  const C = {
    // ---- start here
    playbooks: ['book', () => 'Looking up playbooks', 'read'],
    playbook: ['book', i => `Playbook: ${n(i.name).replace(/_/g, ' ')}`, 'read'],
    // ---- profiles
    clients: ['briefcase', () => 'Listing clients', 'read'],
    todos: ['list', () => 'Checking the to-do list', 'read'],
    todo_done: ['check', i => `Ticking off to-do ${n(i.id)}`, 'write'],
    client_add: ['briefcase', i => `Adding ${n(i.name)} as a client`, 'write'],
    billing_details: ['card', i => (i.updates ? 'Saving our billing details' : 'Checking our billing details'), 'write'],
    invoice_create: ['file', i => `Making an invoice for ${n(i.client)}`, 'write'],
    agreement_create: ['clipboard', i => `Making an agreement with ${n(i.client)}`, 'write'],
    documents: ['list', i => `Listing ${i.kind ? `${n(i.kind)}s` : 'documents'}${i.client ? ` for ${n(i.client)}` : ''}`, 'read'],
    document_open: ['file', i => `Opening document ${n(i.id)}`, 'read'],
    document_delete: ['ban', i => `Deleting document ${n(i.id)}`, 'write'],
    document_status: ['check', i => `Marking document ${n(i.id)} ${n(i.status)}`, 'write'],
    document_rename: ['pencil', i => `Renaming document ${n(i.id)} to ${n(i.name)}`, 'write'],
    client_contact: ['user', i => `${i.poc_name || i.poc_email ? 'Saving' : 'Checking'} ${i.client ? `${n(i.client)}'s` : "this client's"} point of contact`, 'write'],
    email_draft: ['mail', i => `Writing the ${i.kind === 'tracker' ? 'tracker' : 'welcome'} email to ${i.client ? n(i.client) : 'this client'}`, 'write'],
    email_edit: ['mail', i => `Changing email draft ${n(i.id)}`, 'write'],
    email_send: ['mail', i => `Sending email ${n(i.id)} to the client`, 'live'],
    linkedin_status: ['linkedin', () => 'Checking the LinkedIn agent', 'read'],
    linkedin_activity: ['linkedin', i => `LinkedIn activity, last ${n(i.hours || 24)}h`, 'read'],
    linkedin_compare: ['linkedin', i => `Comparing with Lakshya's agent, last ${n(i.hours || 48)}h`, 'read'],
    linkedin_start: ['play', () => 'Starting the LinkedIn agent', 'setup'],
    linkedin_stop: ['stop', () => 'Stopping the LinkedIn agent', 'setup'],
    linkedin_login: ['linkedin', i => `Opening LinkedIn sign-in${(i.accounts || []).length ? ` for ${i.accounts.join(', ')}` : 's'}`, 'setup'],
    linkedin_check: ['linkedin', () => 'Checking the LinkedIn sign-ins', 'read'],
    linkedin_go_live: ['linkedin', () => 'Turning LinkedIn sending on', 'live'],
    linkedin_dry_run: ['linkedin', () => 'LinkedIn back to dry run', 'setup'],
    linkedin_do_not_contact: ['ban', i => `${i.remove ? 'Taking' : 'Adding'} ${n(i.name)} ${i.remove ? 'off' : 'to'} do-not-contact`, 'write'],
    linkedin_import: ['linkedin', i => `Importing Lakshya's LinkedIn data from ${n(i.folder)}`, 'write'],
    linkedin_win_done: ['check', () => 'Ticking off a LinkedIn yes', 'write'],
    linkedin_lists: ['list', () => 'Checking the demo lists', 'read'],
    linkedin_approve_list: ['check', i => `Marking ${n(i.file)} done`, 'write'],
    linkedin_make_list: ['sheet', i => `Making a demo list for ${n(i.name)}`, 'write'],
    emails: ['list', i => `Listing emails${i.client ? ` to ${n(i.client)}` : ''}`, 'read'],
    tracker_log: ['list', i => `Reading ${i.client ? `${n(i.client)}'s` : "this client's"} activity for the tracker`, 'read'],
    tracker_open: ['sheet', i => `Opening ${i.client ? `${n(i.client)}'s` : "this client's"} tracker`, 'read'],
    client_sheet: ['check', i => `Saving ${i.client ? `${n(i.client)}'s` : "this client's"} tracker sheet`, 'write'],
    activity: ['pulse', i => `Live activity${i.client ? ` · ${n(i.client)}` : ''}`, 'read'],
    already_handled: ['check', i => `Checking ${count(i.targets, 'target')} against the team's work`, 'read'],
    client_run: ['play', i => `Agent ${n(i.mode || 'find')} on all of ${i.client ? n(i.client) : "this client"}'s sessions`, 'fleet'],
    client_stop: ['stop', i => `Stopping ${i.client ? n(i.client) : "this client"}'s agents${i.close_browsers ? ' and browsers' : ''}`, 'fleet'],
    profiles: ['card', () => 'Listing profiles', 'read'],
    profile_create: ['plus', i => `Creating profile ${n(i.name)}${i.client ? ` for ${n(i.client)}` : ''}`, 'setup'],
    profile_start: ['play', i => `Starting ${prof(i)}`, 'setup'],
    profile_stop: ['stop', i => `Stopping ${prof(i)}`, 'setup'],
    extension_status: ['puzzle', () => 'Checking the Kestrel extension', 'read'],
    extension_install: ['puzzle', () => 'Installing the Kestrel extension', 'setup'],
    // ---- network
    proxy_check: ['shield', i => `Checking proxy on ${prof(i)}`, 'proxy'],
    proxy_open_app: ['globe', () => 'Opening Kestrel to add a proxy', 'proxy'],
    // ---- limits
    shared_limits: ['gauge', () => 'Checking the shared DM / comment / post pool', 'read'],
    // ---- the agent
    agent_status: ['pulse', i => `Agent status · ${prof(i)}`, 'read'],
    agent_wait: ['clock', i => `Waiting on the agent · ${prof(i)}`, 'read'],
    agent_setup: ['wrench', i => `Setting up the product · ${prof(i)}`, 'write'],
    agent_run: ['search', i => `Agent run (${n(i.mode || 'find')}) · ${prof(i)}`, 'write'],
    agent_job: ['box', i => `Agent job: ${n(i.kind)} · ${prof(i)}`, 'write'],
    agent_ops: ['list', () => 'Listing agent operations', 'read'],
    agent_op: ['sliders', i => `Agent op: ${n(i.op)} · ${prof(i)}`, 'write'],
    agent_stop: ['stop', i => `Stopping the agent · ${prof(i)}`, 'write'],
    // ---- campaigns
    fleet: ['layers', () => 'Campaign overview', 'fleet'],
    review_queue: ['inbox', () => 'Reviewing the queue', 'fleet'],
    profiles_start: ['play', i => `Starting ${count(i.ids, 'profile')}`, 'fleet'],
    profiles_stop: ['stop', i => `Stopping ${count(i.ids, 'profile')}`, 'fleet'],
    fleet_dispatch: ['sliders', i => `Dispatching ${count(i.tasks, 'job')}`, 'fleet'],
    fleet_wait: ['clock', () => 'Waiting for the fleet', 'fleet'],
    fleet_run: ['layers', i => `Running ${n(i.mode || 'find')} on ${count(i.ids, 'profile')}`, 'fleet'],
    // ---- leads
    leads: ['users', i => `Leads${i.status ? ` (${i.status})` : ''} · ${prof(i)}`, 'read'],
    lead_edit: ['pencil', i => `Editing the DM to ${who(i)}`, 'write', who],
    lead_approve: ['check', i => `Approving the DM to ${who(i)}`, 'write', who],
    lead_skip: ['ban', i => `Skipping ${who(i)}`, 'write', who],
    // ---- finding is Claude's job: it queues what it found
    leads_add: ['target', i => `Queuing ${count(i.leads, 'lead')} I found`, 'write'],
    // ---- engagement and conversations
    engagements: ['chat', i => `Replies and mentions · ${prof(i)}`, 'read'],
    engagement_skip: ['ban', () => 'Skipping an engagement', 'write'],
    dm_engager: ['mail', i => `Queueing a DM to an engager · ${prof(i)}`, 'write'],
    read_conversation: ['thread', i => `Reading the conversation with ${who(i)}`, 'read', who],
    // ---- opportunities and posts
    opportunities: ['target', i => `Comment opportunities · ${prof(i)}`, 'read'],
    opportunity_add: ['plus', i => `Adding a comment draft${i.subreddit ? ` in r/${i.subreddit}` : ''}`, 'write'],
    opportunity_edit: ['pencil', () => 'Editing a comment draft', 'write'],
    opportunity_skip: ['ban', () => 'Skipping a comment opportunity', 'write'],
    idea_add: ['bulb', i => `Adding a post idea${i.subreddit ? ` for r/${i.subreddit}` : ''}`, 'write'],
    // ---- LIVE: these act on Reddit
    send_lead: ['mail', i => `Sending the DM to ${who(i)}`, 'live', who],
    reply_dm: ['reply', i => `Replying to ${who(i)}`, 'live', who],
    reply_engagement: ['reply', () => 'Replying to a comment or mention', 'live'],
    post_comment: ['chat', () => 'Posting a comment', 'live'],
    submit_post: ['file', () => 'Publishing a post', 'live'],
    // ---- direct tools (kestrel/mcp_server.py): live only when dry_run is false
    get_profile_status: ['card', () => 'Checking browser profile', 'read'],
    browse_reddit_feed: ['news', i => `Browsing r/${i.subreddit || 'webdev'} (${i.sort || 'hot'})`, 'read'],
    read_reddit_thread: ['book', () => 'Reading thread', 'read'],
    post_reddit_comment: ['chat', i => (i.dry_run === false ? 'Posting comment' : 'Drafting comment (dry run)'), 'direct'],
    send_reddit_dm: ['mail', i => (i.dry_run === false ? `Sending DM to u/${n(i.recipient)}` : `Drafting DM to u/${n(i.recipient)} (dry run)`), 'direct', i => (i.recipient ? `u/${i.recipient}` : '')],
    configure_logging_sop: ['clipboard', i => `Logging preset: ${i.preset || 'standard'}`, 'write'],
    get_proof_screenshot: ['camera', () => 'Loading proof screenshot', 'read'],
  };

  // Jobs and ops that send, reply or publish. Anything else the agent runs only reads, grades and queues.
  const SENDING_JOBS = new Set(['send', 'post', 'replies', 'reply', 'reply_comment', 'submit']);
  const SENDING_MODES = new Set(['dm', 'full']);
  const jobLive = (kind, args) => SENDING_JOBS.has(kind) || (kind === 'run' && SENDING_MODES.has((args || {}).mode));

  const short = name => n(name).replace(/^mcp__kestrel__/, '');
  const isKestrel = name => n(name).startsWith('mcp__kestrel__');

  // Does this call act on Reddit? Decided by what the tool does, never by whether it happens to carry a dry_run flag.
  function isLive(name, input) {
    const s = short(name), i = input || {};
    const e = C[s];
    if (!e) return false;
    if (e[2] === 'live') return true;
    if (e[2] === 'direct') return i.dry_run === false;
    switch (s) {
      case 'agent_run': case 'fleet_run': case 'client_run': return SENDING_MODES.has(i.mode);
      case 'agent_job': return jobLive(i.kind, i.args);
      case 'agent_op': return SENDING_JOBS.has(i.op);
      case 'fleet_dispatch': return (i.tasks || []).some(t => t && jobLive(t.kind, t.args));
      default: return false;
    }
  }

  function present(name, input) {
    const s = short(name), e = C[s], i = input || {};
    return {
      ico: icon(e ? e[0] : isKestrel(name) ? 'k' : 'wrench'),
      title: e ? e[1](i) : s.replace(/_/g, ' '),
      kind: e ? (e[2] === 'direct' ? 'live' : e[2]) : 'other',
      kestrel: isKestrel(name),
      live: isKestrel(name) && isLive(name, i),
      // a tool that could have been live but was a preview
      dry: isKestrel(name) && e && e[2] === 'direct' && i.dry_run !== false,
    };
  }

  // The short argument shown next to a card's title.
  function arg(name, input) {
    const e = C[short(name)];
    return e && e[3] ? n(e[3](input || {})) : '';
  }

  return { catalog: C, names: Object.keys(C), short, isKestrel, isLive, present, arg, SENDING_JOBS, SENDING_MODES, icon, ICONS: P };
});
