"""`kestrel leads ...`: the skill's steps as commands (the skill's rl.sh + scripts, in Kestrel).

  kestrel leads search  <work> <key> <queries.txt> [month|year]   run a batch of searches into <work>/raw/<key>
  kestrel leads threads <work> <key> <post_id> [...]              pull those threads' comments into <work>/raw/<key>
  kestrel leads corpus  <work> <key>[,<key>...] [--since 30]      merge batches into corpus.json, report coverage
  kestrel leads scan    <work> [--title RX] [--subs a,b] ...      candidates, newest first
  kestrel leads get     <work> <id> [...] [--chars 600]           full posts (full author names)
  kestrel leads commenters <work> <key> --rx RX                   commenters whose words show the situation
  kestrel leads build   <work>/leads.json --name <x>demolist --website URL --sheet Name --out-dir DIR
  kestrel leads subs    <words>        kestrel leads about <sub>
  kestrel leads check                  which way to Reddit is in use, and whether it answers
  kestrel leads app                    save a Reddit app's id and secret (reads through Reddit's API)
  kestrel leads skill                  where the skill's instructions are
Queries file: one "sub|query" per line, "-|query" for all of Reddit. Reads only: nothing here posts or sends.
"""
from __future__ import annotations

import json
import runpy
import sys
from pathlib import Path

from . import reader

HERE = Path(__file__).resolve().parent
SCRIPTS = {n: HERE / "scripts" / f"{n}.py" for n in ("corpus", "scan", "get", "commenters")}
SCRIPTS["build"] = HERE / "scripts" / "build_xlsx.py"


def _line(data) -> str:
    return json.dumps({"data": data}, ensure_ascii=False)


def search_batch(work: str, key: str, queries: str, t: str = "month") -> str:
    d = Path(work) / "raw" / key
    d.mkdir(parents=True, exist_ok=True)
    for f in d.iterdir():
        f.unlink()
    lines = [x for x in Path(queries).read_text().splitlines() if "|" in x and x.split("|", 1)[1].strip()]
    n = empty = capped = 0
    for i, ln in enumerate(lines, 1):
        sub, q = (x.strip() for x in ln.split("|", 1))
        f = d / f"{i:03d}.json"
        try:
            posts = reader.search(q, sub=None if sub in ("", "-") else sub, t=t, limit=100)
            f.write_text(_line(posts))
        except Exception as e:  # one bad search never loses the batch
            posts = []
            f.write_text("")
            print(f"  {sub}|{q}: {str(e)[:160]}", file=sys.stderr)
        (d / f"{i:03d}.json.q").write_text(f"{sub}|{q}")
        n += 1
        empty += not posts
        capped += len(posts) >= 100
    (d / "DONE").touch()
    return f"batch '{key}': {n} searches ({reader.source()}), {empty} empty, {capped} hit the 100 cap -> {d}"


def thread_batch(work: str, key: str, ids: list[str]) -> str:
    d = Path(work) / "raw" / key
    d.mkdir(parents=True, exist_ok=True)
    got = 0
    for t in ids:
        try:
            j = reader.thread(t)
            (d / f"{t}.json").write_text(_line(j) if j else "")
            got += bool(j)
        except Exception as e:
            (d / f"{t}.json").write_text("")
            print(f"  {t}: {str(e)[:160]}", file=sys.stderr)
    (d / "DONE").touch()
    return f"threads '{key}': {got} of {len(ids)} pulled -> {d}"


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd in SCRIPTS:
        sys.argv = [str(SCRIPTS[cmd]), *rest]
        sys.path.insert(0, str(HERE / "scripts"))
        runpy.run_path(str(SCRIPTS[cmd]), run_name="__main__")
    elif cmd == "search":
        if len(rest) < 3:
            raise SystemExit("usage: kestrel leads search <work> <key> <queries.txt> [month|year]")
        print(search_batch(rest[0], rest[1], rest[2], rest[3] if len(rest) > 3 else "month"))
    elif cmd == "threads":
        if len(rest) < 3:
            raise SystemExit("usage: kestrel leads threads <work> <key> <post_id> [...]")
        print(thread_batch(rest[0], rest[1], rest[2:]))
    elif cmd == "subs":
        print(json.dumps(reader.subs(" ".join(rest)), indent=1, ensure_ascii=False))
    elif cmd == "about":
        print(json.dumps(reader.about(rest[0]), indent=1, ensure_ascii=False))
    elif cmd == "check":
        print(json.dumps(reader.check(), indent=1))
    elif cmd == "app":
        import getpass
        cid = input("Reddit app client id: ").strip()
        try:
            reader.save_app(cid, getpass.getpass("Reddit app secret (hidden): ").strip())
        except Exception as e:
            raise SystemExit(f"Not saved: {e}")
        print("Saved in the Keychain (kestrel-reddit). Lead lists now read through Reddit's API.")
    elif cmd == "skill":
        print(HERE / "skill" / "SKILL.md")
    else:
        raise SystemExit(f"no such command: {cmd}\n{__doc__}")
