// The live team panel's logic: matching the team's actions to what's on a Reddit page, and how they read.
import assert from 'node:assert/strict';
import { ago, describe, matches, normThread, normUser, valid, type ActivityEvent } from '../lib/page/activity';

const ev = (o: Partial<ActivityEvent>): ActivityEvent => ({ id: 1, kind: 'dm', target: 'someone', status: 'done', profile: 'acme-2', at: 1000, updated: 1000, ...o });

// the server stores people lower-case without u/, threads as a path without the host or a trailing slash
assert.equal(normUser('u/SomeOne/'), 'someone');
assert.equal(normUser('/user/Bob'), 'bob');
assert.equal(normThread('https://www.reddit.com/r/SaaS/comments/abc/Title/?utm=1#c'), '/r/saas/comments/abc/title');

// wording: done, in progress, failed
assert.equal(describe(ev({ subreddit: 'saas' }), 1000 + 180), 'acme-2 DMed u/someone · r/saas · 3m ago');
assert.equal(describe(ev({ status: 'claimed' }), 1000), 'acme-2 is DMing u/someone · just now');
assert.equal(describe(ev({ kind: 'comment', target: '/r/x/comments/1/t', title: 'Need a CRM' }), 1000 + 7200), 'acme-2 commented on "Need a CRM" · 2h ago');
assert.equal(describe(ev({ status: 'failed', profile: null }), 1000), "An account couldn't DM u/someone · just now");
assert.equal(ago(0, 86400 * 3), '3d ago');

// matching: people by name (any case), threads by link; the newest action wins; failures don't count as handled
const events = [
  ev({ id: 1, target: 'alice', updated: 100 }),
  ev({ id: 2, target: 'alice', kind: 'reply', updated: 200 }),
  ev({ id: 3, kind: 'comment', target: '/r/saas/comments/abc/title', updated: 150 }),
  ev({ id: 4, target: 'bob', status: 'failed' }),
];
const m = matches(events, ['Alice', 'bob', 'carol'], ['https://www.reddit.com/r/SaaS/comments/abc/title/', '/r/other/comments/zzz/x']);
assert.deepEqual(m.users.map(([u, e]) => [u, e.id]), [['Alice', 2]]);
assert.deepEqual(m.threads.map(([, e]) => e.id), [3]);

// only well-formed payloads are taken (a page can post anything)
assert.ok(valid({ me: 1, doing: '', working: [], events: [], at: 1 }));
assert.ok(!valid({ working: 'x', events: [] }) && !valid(null) && !valid({ events: [] }));

console.log('activity OK');
