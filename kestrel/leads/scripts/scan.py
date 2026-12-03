#!/usr/bin/env python3
"""Scan the corpus with regexes and print compact one-line candidates (newest first).

usage: scan.py <work> [--title RX] [--body RX] [--any RX] [--subs a,b,c] [--exclude RX]
               [--since 30] [--until 0] [--min-comments 0] [--limit 80] [--body-chars 80] [--skip ids_file]
  --title   regex on title           --body  regex on title+first 900 chars of body
  --any     regex on title OR body   --subs  comma list (case-insensitive) of subreddits to keep
  --exclude regex on title to drop (a default junk/vendor list is always applied)
Output: id  sub  MM-DD  cN  u/author | title || body-start
"""
import argparse, re, datetime
from common import load_corpus

DEFAULT_EX = (r"^(i built|i made|we built|we made|built |launch|introducing|announcing|show hn|check out|my new|open.?sourc|\[wts|\[h\]|\[offer|\[for hire|\[hiring)"
              r"|am i cooked|we are so cooked|\bis cooked\b|giveaway|referral|promo code|discount code|% off")
ap = argparse.ArgumentParser()
ap.add_argument('work')
for f in ('title', 'body', 'any', 'exclude'): ap.add_argument('--' + f)
ap.add_argument('--subs'); ap.add_argument('--skip')
ap.add_argument('--since', type=int, default=30); ap.add_argument('--until', type=int, default=0)
ap.add_argument('--min-comments', type=int, default=0)
ap.add_argument('--limit', type=int, default=80); ap.add_argument('--body-chars', type=int, default=80)
a = ap.parse_args()
P = load_corpus(a.work)
today = datetime.date.today()
lo = (today - datetime.timedelta(days=a.since)).isoformat()
hi = (today - datetime.timedelta(days=a.until)).isoformat() + 'T99'
subs = {s.strip().lower() for s in a.subs.split(',')} if a.subs else None
skip = set(open(a.skip).read().split()) if a.skip else set()
R = lambda x: re.compile(x, re.I) if x else None
rt, rb, ra, rx, dx = R(a.title), R(a.body), R(a.any), R(a.exclude), re.compile(DEFAULT_EX, re.I)
out = []
for i, p in P.items():
    if i in skip or not (lo <= p['created'] <= hi): continue
    if subs and p['subreddit'].lower() not in subs: continue
    if p.get('num_comments', 0) < a.min_comments: continue
    t = p['title']; tb = t + ' ' + (p.get('body') or '')[:900]
    if dx.search(t) or (rx and rx.search(t)): continue
    if rt and not rt.search(t): continue
    if rb and not rb.search(tb): continue
    if ra and not ra.search(tb): continue
    out.append((i, p))
out.sort(key=lambda x: x[1]['created'], reverse=True)
print(f"{len(out)} match (showing {min(len(out), a.limit)})")
for i, p in out[:a.limit]:
    b = (p.get('body') or '')[:a.body_chars].replace('\n', ' ')
    print(f"{i} {p['subreddit'][:12]} {p['created'][5:10]} c{p.get('num_comments',0)} u/{p['author']} | {p['title'][:100]}" + (f" || {b}" if a.body_chars else ''))
