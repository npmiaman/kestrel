#!/usr/bin/env python3
"""Find commenters in pulled threads whose own words show the situation.

usage: commenters.py <work> <threads_key> --rx REGEX [--since 30] [--per-thread 10] [--chars 200]
Skips AutoModerator, the post author, repeats, very short/very long comments.
Output per thread, then: u/<full author> MM-DD | comment start
Use the thread URL as the lead's link; note the commenter in the Why column.
"""
import argparse, re, datetime
from common import threads

ap = argparse.ArgumentParser()
ap.add_argument('work'); ap.add_argument('key')
ap.add_argument('--rx', required=True)
ap.add_argument('--since', type=int, default=30); ap.add_argument('--per-thread', type=int, default=10)
ap.add_argument('--chars', type=int, default=200)
a = ap.parse_args()
rx = re.compile(a.rx, re.I)
cut = (datetime.date.today() - datetime.timedelta(days=a.since)).isoformat()
for tid, j in threads(a.work, a.key).items():
    post = j['post']; cs = j.get('comments', [])
    print(f"\n## {tid} r/{post['subreddit']} | {post['title'][:80]} | {len(cs)} comments\n   {post['url']}")
    seen = set(); n = 0
    for c in cs:
        au = c.get('author') or ''
        if au in ('AutoModerator', '[deleted]', post['author']) or au in seen: continue
        b = c.get('body') or ''
        if not (30 < len(b) < 900) or c.get('created', '') < cut or not rx.search(b): continue
        seen.add(au); n += 1
        if n <= a.per_thread:
            print(f"   u/{au} {c['created'][5:10]} | {b[:a.chars]!r}")
