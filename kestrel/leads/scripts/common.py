"""Shared loaders for the reddit-leads scripts."""
import glob, json, os, datetime

def posts_from_dir(d):
    """Yield (query_label, [posts]) for every search JSON in a pulled batch dir."""
    for f in sorted(glob.glob(os.path.join(d, '*.json'))):
        t = open(f).read().strip()
        q = open(f + '.q').read().strip() if os.path.exists(f + '.q') else os.path.basename(f)
        if not t:
            yield q, None
            continue
        try:
            j = json.loads(t.splitlines()[0])
        except Exception:
            yield q, None
            continue
        data = j.get('data', {})
        ps = data.get('posts') if isinstance(data, dict) and 'posts' in data else data
        yield q, ps if isinstance(ps, list) else None

def load(work, keys, since_days=30):
    """Merge posts from <work>/raw/<key> for each key, keeping those newer than since_days."""
    cut = (datetime.date.today() - datetime.timedelta(days=since_days)).isoformat()
    P = {}
    for k in keys:
        for _, ps in posts_from_dir(os.path.join(work, 'raw', k)):
            for p in ps or []:
                if p.get('created', '') >= cut:
                    P[p['id']] = p
    return P

def load_corpus(work):
    f = os.path.join(work, 'corpus.json')
    return json.load(open(f)) if os.path.exists(f) else {}

def threads(work, key):
    T = {}
    for f in glob.glob(os.path.join(work, 'raw', key, '*.json')):
        t = open(f).read().strip()
        if not t:
            continue
        try:
            j = json.loads(t.splitlines()[0])['data']
        except Exception:
            continue
        T[j['post']['id']] = j
    return T
