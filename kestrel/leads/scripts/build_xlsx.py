#!/usr/bin/env python3
"""Build the lead sheet (xlsx + csv) from <work>/leads.json, enforcing the message rules.

leads.json = list of objects:
  {
    "id":      "1xabc12",            # post id (for a comment lead: the thread's post id)
    "user":    "SomeCommenter",      # ONLY for comment leads (full name as printed by commenters.py)
    "segment": "Trek planner",
    "signal":  "Stated" | "Situation" | "Comment",
    "grade":   "Good" | "Maybe" | "Long shot",
    "why":     "what the post shows and what is unconfirmed",
    "comment": "optional public comment (< 400 chars)",
    "dm":      "the DM (< 500 chars)"
  }

usage: build_xlsx.py <work>/leads.json --name <product>demolist --website https://site [--sheet Product] [--no-comment]
       [--since 30] [--allow-older 60] [--out-dir ~/Desktop]
Checks: post exists in corpus (or thread for comments); date within --since days (older allowed up to
--allow-older but the Why must start with "Older post"); one lead per author; no em/en dashes; no links;
lengths. Fails loudly listing every problem.
"""
import argparse, json, os, re, sys, csv, glob, datetime, collections
sys.path.insert(0, os.path.dirname(__file__))
from common import load_corpus

ap = argparse.ArgumentParser()
ap.add_argument('leads'); ap.add_argument('--name', required=True)
ap.add_argument('--sheet', default='Leads'); ap.add_argument('--no-comment', action='store_true')
ap.add_argument('--since', type=int, default=30); ap.add_argument('--allow-older', type=int, default=60)
ap.add_argument('--out-dir', default=os.path.expanduser('~/Desktop'))
ap.add_argument('--website', default='No website', help='product site, shown in every row')
a = ap.parse_args()
work = os.path.dirname(os.path.abspath(a.leads))
L = json.load(open(a.leads))
P = load_corpus(work)
TH = {}
for f in glob.glob(os.path.join(work, 'raw', '*', '*.json')):
    t = open(f).read().strip()
    if '"comments"' not in t[:200000]: continue
    try:
        j = json.loads(t.splitlines()[0])['data']
        if 'post' in j: TH[j['post']['id']] = j
    except Exception: pass

today = datetime.date.today()
cut = (today - datetime.timedelta(days=a.since)).isoformat()
cut_old = (today - datetime.timedelta(days=a.allow_older)).isoformat()
DASH = re.compile('[–—]'); LINK = re.compile(r'(https?://|www\.|\.com\b)', re.I)
errs, rows, seen = [], [], set()
for n, l in enumerate(L, 1):
    tag = f"#{n} {l.get('id')}"
    for k in ('id', 'segment', 'signal', 'dm'):
        if not l.get(k): errs.append(f"{tag}: missing {k}")
    if l.get('user'):  # comment lead
        j = TH.get(l['id'])
        if not j: errs.append(f"{tag}: thread not pulled"); continue
        cs = [c for c in j['comments'] if c.get('author') == l['user']]
        if not cs: errs.append(f"{tag}: commenter {l['user']} not in thread (use the full name)"); continue
        user, created, url, sub = l['user'], cs[0]['created'], j['post']['url'], j['post']['subreddit']
        title = 'Comment on: ' + j['post']['title']; ncom = j['post'].get('num_comments', 0)
    else:
        p = P.get(l['id']) or (TH.get(l['id']) or {}).get('post')
        if not p: errs.append(f"{tag}: not in corpus"); continue
        user, created, url, sub, title, ncom = p['author'], p['created'], p['url'], p['subreddit'], p['title'], p.get('num_comments', 0)
    if created < cut_old: errs.append(f"{tag}: older than {a.allow_older}d ({created[:10]})")
    elif created < cut and not (l.get('why') or '').lower().startswith('older post'):
        errs.append(f"{tag}: older than {a.since}d ({created[:10]}) - start Why with 'Older post (date).'")
    if user in seen: errs.append(f"{tag}: duplicate author {user}")
    seen.add(user)
    for k, lim in (('dm', 500), ('comment', 400)):
        t = l.get(k) or ''
        if DASH.search(t): errs.append(f"{tag}: {k} has an em/en dash")
        if LINK.search(t): errs.append(f"{tag}: {k} has a link")
        if len(t) >= lim: errs.append(f"{tag}: {k} is {len(t)} chars (limit {lim})")
    if DASH.search(l.get('why') or ''): errs.append(f"{tag}: why has an em/en dash")
    d = datetime.date.fromisoformat(created[:10])
    rows.append(dict(segment=l['segment'], grade=l.get('grade', ''), signal=l['signal'], user='u/' + user,
                     url=url, posted=f"{d.day} {d.strftime('%b')}", age=(today - d).days,
                     why=f"r/{sub}, {ncom} comments. {title[:90]}. {l.get('why','')}".strip(),
                     comment=l.get('comment', ''), dm=l['dm']))
if errs:
    print(f"{len(errs)} problem(s):"); [print('  ' + e) for e in errs]; sys.exit(1)

cols = ['#', 'Company website', 'Segment', 'Grade', 'Signal', 'Reddit user', 'Link', 'Posted', 'Why reach out'] + ([] if a.no_comment else ['Step 1: Comment']) + ['DM to send']
def vals(i, r):
    return [i, a.website, r['segment'], r['grade'], r['signal'], r['user'], r['url'], r['posted'], r['why']] + ([] if a.no_comment else [r['comment']]) + [r['dm']]

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
wb = Workbook(); ws = wb.active; ws.title = a.sheet[:31]
ws.append(cols)
for i, r in enumerate(rows, 1):
    ws.append(vals(i, r)); c = ws.cell(i + 1, 7)
    if a.website.startswith('http'): w2 = ws.cell(i + 1, 2); w2.hyperlink = a.website; w2.font = Font(color='0563C1', underline='single')
    c.hyperlink = r['url']; c.font = Font(color='0563C1', underline='single')
for c in ws[1]:
    c.font = Font(bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor='233559'); c.alignment = Alignment(wrap_text=True, vertical='center')
widths = [5, 26, 22, 10, 12, 22, 46, 8, 60] + ([] if a.no_comment else [52]) + [60]
for idx, w in enumerate(widths): ws.column_dimensions[chr(65 + idx)].width = w
for row in ws.iter_rows(min_row=2):
    for c in row: c.alignment = Alignment(wrap_text=True, vertical='top')
ws.freeze_panes = 'A2'
os.makedirs(a.out_dir, exist_ok=True)
xlsx = os.path.join(a.out_dir, a.name + '.xlsx'); wb.save(xlsx); wb.save(os.path.join(work, a.name + '.xlsx'))
with open(os.path.join(work, a.name + '.csv'), 'w', newline='') as f:
    w = csv.writer(f, lineterminator='\n'); w.writerow(cols)
    for i, r in enumerate(rows, 1): w.writerow(vals(i, r))

ages = sorted(r['age'] for r in rows)
print(f"{len(rows)} leads -> {xlsx}  (+ {a.name}.csv in {work})")
print('by segment:', dict(collections.Counter(r['segment'] for r in rows)))
print('by signal :', dict(collections.Counter(r['signal'] for r in rows)))
print('by grade  :', dict(collections.Counter(r['grade'] or '?' for r in rows)))
if ages:
    b = collections.Counter('0-2d' if x <= 2 else '3-7d' if x <= 7 else '8-14d' if x <= 14 else '15-30d' if x <= 30 else '31d+' for x in ages)
    print(f"age: median {ages[len(ages)//2]}d, oldest {ages[-1]}d,", dict(b))
