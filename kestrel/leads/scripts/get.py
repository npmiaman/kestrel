#!/usr/bin/env python3
"""Print full details for chosen post ids from the corpus (full author names — use these, never truncated ones).

usage: get.py <work> <id> [<id> ...] [--chars 600]
"""
import argparse
from common import load_corpus

ap = argparse.ArgumentParser()
ap.add_argument('work'); ap.add_argument('ids', nargs='+')
ap.add_argument('--chars', type=int, default=600)
a = ap.parse_args()
P = load_corpus(a.work)
for i in a.ids:
    p = P.get(i)
    if not p:
        print(f"## {i} MISSING (not in corpus)\n"); continue
    print(f"## {i} r/{p['subreddit']} {p['created'][:10]} c{p.get('num_comments',0)} u/{p['author']}\n{p['url']}\nT: {p['title']}\nB: {(p.get('body') or '')[:a.chars].replace(chr(10),' ')}\n")
