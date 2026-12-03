#!/usr/bin/env python3
"""Merge pulled search batches into <work>/corpus.json and report coverage.

usage: corpus.py <work> <key>[,<key>...] [--since 30]
Adds to any existing corpus.json (so you can merge batches over time).
Prints per-batch: queries, empty results, queries that hit the 100 cap, posts in window,
and the top subreddits — use it to see which queries are pulling junk.
"""
import argparse, json, os, collections
from common import posts_from_dir, load

ap = argparse.ArgumentParser()
ap.add_argument('work'); ap.add_argument('keys')
ap.add_argument('--since', type=int, default=30)
a = ap.parse_args()
keys = a.keys.split(',')
for k in keys:
    n = empty = capped = 0; cappedq = []
    for q, ps in posts_from_dir(os.path.join(a.work, 'raw', k)):
        n += 1
        if not ps: empty += 1
        elif len(ps) >= 100: capped += 1; cappedq.append(q)
    print(f"[{k}] queries {n}  empty {empty}  hit-100-cap {capped}")
    for q in cappedq[:12]: print(f"   capped: {q}")
P = load(a.work, keys, a.since)
f = os.path.join(a.work, 'corpus.json')
C = json.load(open(f)) if os.path.exists(f) else {}
before = len(C); C.update(P)
json.dump(C, open(f, 'w'))
print(f"posts in last {a.since}d from these batches: {len(P)}; corpus now {len(C)} (was {before})")
print('top subs:', collections.Counter(p['subreddit'] for p in P.values()).most_common(25))
