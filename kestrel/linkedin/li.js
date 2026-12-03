// Runs inside a linkedin.com page of the right account. Same Voyager calls the cloud tasks use.
(() => {
  if (window.__pg && window.__pg.v === 3) return 'ok';
  const csrf = () => (document.cookie.match(/JSESSIONID="?([^";]+)/) || [])[1];
  const E = s => encodeURIComponent(s).replace(/\(/g, '%28').replace(/\)/g, '%29');
  const bad = st => st === 429 || st === 999 || st === 403;
  const get = async (url, accept) => {
    const r = await fetch(url, { headers: { 'csrf-token': csrf(), accept: accept || 'application/graphql' } });
    if (bad(r.status) || (r.redirected && /checkpoint|authwall|login/.test(r.url))) throw new Error('BLOCKED ' + r.status + ' ' + r.url);
    if (r.status >= 400) throw new Error('HTTP ' + r.status);
    return r.json();
  };
  let myId = null;
  window.__pg = {
    v: 3,
    async me() {
      const m = await get('/voyager/api/me', 'application/json');
      const mp = m.miniProfile || {};
      myId = (mp.entityUrn || '').split(':').pop();
      return { id: myId, name: (mp.firstName || '') + ' ' + (mp.lastName || '') };
    },
    // conversations with activity after sinceMs (1:1 only), newest first
    async convs(sinceMs, maxPages) {
      if (!myId) await this.me();
      const mb = E('urn:li:fsd_profile:' + myId);
      let cur = null, out = [];
      for (let p = 0; p < (maxPages || 3); p++) {
        const base = '(query:(predicateUnions:List((conversationCategoryPredicate:(category:PRIMARY_INBOX)))),count:20,mailboxUrn:' + mb;
        const v = cur ? base + ',nextCursor:' + E(cur) + ')' : base + ',lastUpdatedBefore:' + Date.now() + ')';
        const j = await get('/voyager/api/voyagerMessagingGraphQL/graphql?queryId=messengerConversations.cee0648f17e09c88a360194008a806c5&variables=' + v);
        const d = Object.values(j.data || {}).find(x => x && x.elements);
        if (!d) break;
        let older = false;
        for (const c of d.elements) {
          if ((c.lastActivityAt || 0) < sinceMs) { older = true; continue; }
          const ps = (c.conversationParticipants || []).filter(x => !(x.hostIdentityUrn || '').includes(myId));
          if (c.groupChat || ps.length !== 1) continue;
          const m = (ps[0].participantType || {}).member || {};
          out.push({
            urn: c.entityUrn, at: c.lastActivityAt,
            first: (m.firstName || {}).text || '', last: (m.lastName || {}).text || '',
            headline: ((m.headline || {}).text || '').slice(0, 160),
            profileUrl: m.profileUrl || '', pUrn: ps[0].hostIdentityUrn || ''
          });
        }
        cur = d.metadata && d.metadata.nextCursor;
        if (older || !cur) break;
        await new Promise(r => setTimeout(r, 700 + Math.random() * 600));
      }
      return out;
    },
    // messages oldest first: {mine, at, text, recalled}
    async msgs(urn) {
      if (!myId) await this.me();
      const j = await get('/voyager/api/voyagerMessagingGraphQL/graphql?queryId=messengerMessages.b88ffdf26effae7a346a4df9ee0e764c&variables=(conversationUrn:' + E(urn) + ')');
      const d = Object.values(j.data || {}).find(x => x && x.elements) || { elements: [] };
      return d.elements.map(x => ({
        mine: ((x.sender || {}).hostIdentityUrn || '').includes(myId),
        at: x.deliveredAt || 0,
        text: (x.body || {}).text || '',
        recalled: x.messageBodyRenderFormat === 'RECALLED'
      })).sort((a, b) => a.at - b.at);
    },

    // recent connections, newest first: {urn, slug, first, last, headline, at}
    async connections(pages) {
      const out = [];
      for (let p = 0; p < (pages || 2); p++) {
        const j = await get('/voyager/api/relationships/dash/connections?decorationId=com.linkedin.voyager.dash.deco.web.mynetwork.ConnectionListWithProfile-16&count=40&q=search&sortType=RECENTLY_ADDED&start=' + (p * 40), 'application/vnd.linkedin.normalized+json+2.1');
        const inc = j.included || [];
        const prof = {};
        for (const x of inc) if (x.publicIdentifier && x.entityUrn) prof[x.entityUrn] = x;
        let n = 0;
        for (const x of inc) {
          if (!x.createdAt || !x.connectedMember) continue;
          n++;
          const pr = prof[x.connectedMember] || {};
          out.push({ urn: x.connectedMember, slug: pr.publicIdentifier || '', first: pr.firstName || '', last: pr.lastName || '',
                     headline: (pr.headline || '').slice(0, 200), at: x.createdAt });
        }
        if (n < 40) break;
        await new Promise(r => setTimeout(r, 900 + Math.random() * 900));
      }
      return out.sort((a, b) => b.at - a.at);
    },
    // first message to someone we have no conversation with
    async sendNew(profileUrn, text) {
      if (!myId) await this.me();
      const tb = Array.from(crypto.getRandomValues(new Uint8Array(16))).map(b => String.fromCharCode(b)).join('');
      const r = await fetch('/voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage', {
        method: 'POST',
        headers: { 'csrf-token': csrf(), 'content-type': 'text/plain;charset=UTF-8', accept: 'application/json', 'x-restli-protocol-version': '2.0.0' },
        body: JSON.stringify({ message: { body: { attributes: [], text }, renderContentUnions: [], originToken: crypto.randomUUID() },
          mailboxUrn: 'urn:li:fsd_profile:' + myId, trackingId: tb, dedupeByClientGeneratedToken: false, hostRecipientUrns: [profileUrn] })
      });
      const t = await r.text();
      return { ok: r.status < 300, status: r.status, err: r.status < 300 ? '' : t.slice(0, 300) };
    },
    async send(urn, text, file) {
      if (!myId) await this.me();
      let rcu = [];
      if (file) {
        const bin = atob(file.b64); const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        const meta = await fetch('/voyager/api/voyagerVideoDashMediaUploadMetadata?action=upload', {
          method: 'POST', headers: { 'csrf-token': csrf(), 'content-type': 'application/json', accept: 'application/json' },
          body: JSON.stringify({ mediaUploadType: 'MESSAGING_FILE_ATTACHMENT', fileSize: bytes.length, filename: file.name })
        }).then(r => r.json());
        const v = meta.value;
        const up = await fetch(v.singleUploadUrl, { method: 'PUT', headers: Object.assign({ 'csrf-token': csrf(), 'content-type': file.mime }, v.singleUploadHeaders || {}), body: bytes });
        if (up.status >= 300) return { ok: false, status: up.status, err: 'upload' };
        rcu = [{ file: { assetUrn: v.urn, byteSize: bytes.length, mediaType: file.mime, name: file.name, url: '' } }];
      }
      const tb = Array.from(crypto.getRandomValues(new Uint8Array(16))).map(b => String.fromCharCode(b)).join('');
      const r = await fetch('/voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage', {
        method: 'POST',
        headers: { 'csrf-token': csrf(), 'content-type': 'text/plain;charset=UTF-8', accept: 'application/json', 'x-restli-protocol-version': '2.0.0' },
        body: JSON.stringify({ message: { body: { attributes: [], text }, renderContentUnions: rcu, conversationUrn: urn, originToken: crypto.randomUUID() },
          mailboxUrn: 'urn:li:fsd_profile:' + myId, trackingId: tb, dedupeByClientGeneratedToken: false })
      });
      const t = await r.text();
      return { ok: r.status < 300, status: r.status, err: r.status < 300 ? '' : t.slice(0, 300) };
    }
  };
  return 'ok';
})();
