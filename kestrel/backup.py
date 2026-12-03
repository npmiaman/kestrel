"""Backups of everything Kestrel keeps, in a separate place, so nothing is lost if a database breaks or a folder is deleted.

What's backed up:
- the server's database (clients, to-dos, team, browser profiles' records, activity) and its blobs (the encrypted browser profiles),
- the chats database (every chat in the VS Code panel),
- the documents database (every invoice and agreement, with the PDF itself stored inside it, and our billing details),
- the app's config.json (sign-in and the team-key vault, without which a restored copy couldn't open encrypted data).

Where: ~/Library/Application Support/Kestrel Backups/ (or KESTREL_BACKUP_DIR), outside Kestrel's own folders:
- live/   a copy of every database kept current: refreshed every few minutes when anything changed,
- daily/YYYY-MM-DD/   a dated snapshot, one a day, kept for 30 days.
Copies are made with SQLite's online backup (safe while Kestrel is writing) and checked with integrity_check before they replace
the previous copy. Restore: `kestrel backups restore <daily date | live>` with Kestrel stopped; what was there is set aside first.

This Mac only for now (Aman, 2 Dec 2026). An off-Mac copy (hosted Postgres or Google Drive) can be added on top later.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path

KEEP_DAYS = 30
EVERY_SECONDS = 300
_lock = threading.Lock()


def backup_dir() -> Path:
    return Path(os.environ.get("KESTREL_BACKUP_DIR") or "~/Library/Application Support/Kestrel Backups").expanduser()


def _app_home() -> Path:
    from .client import HOME
    return Path(HOME)


def _server_home() -> Path:
    from .compat import default_dir, env
    return Path(env("DATA") or default_dir(".kestrel-server")).expanduser()


def sources() -> dict[str, Path]:
    """The databases, by the name their copy gets."""
    return {"server": _server_home() / "kestrel.db", "chats": _app_home() / "chats.db", "documents": _app_home() / "documents.db",
            "linkedin": _app_home() / "linkedin" / "linkedin.db"}


def extras() -> dict[str, Path]:
    """Files and folders that aren't databases but are needed to use a restore."""
    return {"config.json": _app_home() / "config.json", "server-blobs": _server_home() / "blobs",
            "linkedin-config.json": _app_home() / "linkedin" / "config.json", "linkedin-targets.json": _app_home() / "linkedin" / "targets.json"}


def _copy_db(src: Path, dest: Path) -> int:
    """SQLite online backup into dest (via a temp file), checked before it replaces the old copy. Returns the size."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.unlink(missing_ok=True)
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d)
        ok = d.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        d.close()
        s.close()
    if ok != "ok":
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"the copy of {src.name} failed its integrity check: {ok}")
    tmp.replace(dest)
    return dest.stat().st_size


def _copy_extra(src: Path, dest: Path) -> None:
    if src.is_dir():
        tmp = dest.with_name(dest.name + ".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src, tmp)
        shutil.rmtree(dest, ignore_errors=True)
        tmp.replace(dest)
    elif src.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)


def _stamp(p: Path) -> str:
    """What a database looks like on disk: the file's size and time, and its WAL's when the WAL holds anything. (An empty WAL is
    left behind by any reader, our own backup included, and is no change.)"""
    st = p.stat()
    wal = p.with_name(p.name + "-wal")
    w = wal.stat() if wal.exists() else None
    return f"{st.st_size}:{st.st_mtime_ns}" + (f"+{w.st_size}:{w.st_mtime_ns}" if w and w.st_size else "")


def _write_into(folder: Path, only_changed: bool) -> dict:
    copied, skipped, errors = [], [], []
    seen = {}
    try:
        seen = json.loads((folder / "manifest.json").read_text()).get("stamps", {})
    except (OSError, ValueError):
        pass
    stamps = dict(seen)
    for name, src in sources().items():
        if not src.exists():
            continue
        st = _stamp(src)
        if only_changed and seen.get(name) == st and (folder / f"{name}.db").exists():
            skipped.append(name)
            continue
        try:
            _copy_db(src, folder / f"{name}.db")
            stamps[name] = st
            copied.append(name)
        except Exception as e:  # one bad source never stops the others
            errors.append(f"{name}: {e}")
    for name, src in extras().items():
        try:
            _copy_extra(src, folder / name)
        except Exception as e:
            errors.append(f"{name}: {e}")
    manifest = {"at": time.time(), "stamps": stamps, "copied": copied, "errors": errors,
                "files": {p.name: p.stat().st_size for p in folder.iterdir() if p.is_file() and not p.name.endswith(".tmp")}}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return {"copied": copied, "unchanged": skipped, "errors": errors}


def run(force_snapshot: bool = False) -> dict:
    """Refresh the live copy (only what changed), make today's snapshot if there isn't one, drop snapshots older than 30 days."""
    with _lock:
        root = backup_dir()
        root.mkdir(parents=True, exist_ok=True)
        live = _write_into(root / "live", only_changed=True)
        today = root / "daily" / dt.date.today().isoformat()
        snap = None
        if force_snapshot or not (today / "manifest.json").exists():
            today.mkdir(parents=True, exist_ok=True)
            snap = _write_into(today, only_changed=False)
        cutoff = dt.date.today() - dt.timedelta(days=KEEP_DAYS)
        for d in (root / "daily").glob("*"):
            try:
                if dt.date.fromisoformat(d.name) < cutoff:
                    shutil.rmtree(d, ignore_errors=True)
            except ValueError:
                pass
        out = {"at": time.time(), "live": live, "snapshot": snap, "dir": str(root)}
        (root / "last-run.json").write_text(json.dumps(out, indent=1))
        return out


def status() -> dict:
    root = backup_dir()
    try:
        last = json.loads((root / "last-run.json").read_text())
    except (OSError, ValueError):
        last = None
    snaps = []
    for d in sorted((root / "daily").glob("*"), reverse=True):
        try:
            m = json.loads((d / "manifest.json").read_text())
        except (OSError, ValueError):
            continue
        snaps.append({"date": d.name, "at": m.get("at"), "size": sum(m.get("files", {}).values()), "errors": m.get("errors", [])})
    live = root / "live"
    return {"dir": str(root), "last": last, "snapshots": snaps, "keep_days": KEEP_DAYS, "every_minutes": EVERY_SECONDS // 60,
            "live_size": sum(p.stat().st_size for p in live.glob("*.db")) if live.exists() else 0,
            "ok": bool(last) and not (last.get("live", {}).get("errors") or (last.get("snapshot") or {}).get("errors"))}


def restore(which: str) -> dict:
    """Put a backup back: "live" or a daily date (YYYY-MM-DD). Run with Kestrel stopped. Whatever is there now is first set aside
    in the backup folder (before-restore-<time>/), so a restore can itself be undone."""
    root = backup_dir()
    src = root / "live" if which == "live" else root / "daily" / which
    if not (src / "manifest.json").exists():
        raise ValueError(f"no backup called {which!r} in {root}")
    aside = root / f"before-restore-{dt.datetime.now():%Y%m%d-%H%M%S}"
    aside.mkdir(parents=True)
    _write_into(aside, only_changed=False)
    put = []
    for name, dest in sources().items():
        if (src / f"{name}.db").exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            for side in (dest.with_name(dest.name + "-wal"), dest.with_name(dest.name + "-shm")):
                side.unlink(missing_ok=True)
            shutil.copy2(src / f"{name}.db", dest)
            put.append(name)
    for name, dest in extras().items():
        if (src / name).exists():
            _copy_extra(src / name, dest)
            put.append(name)
    return {"restored": put, "from": str(src), "set_aside": str(aside)}


def start_background() -> threading.Thread:
    """The Kestrel app runs this: a backup now, then every EVERY_SECONDS."""
    def loop():
        while True:
            try:
                run()
            except Exception as e:  # never take the app down; the next round tries again
                try:
                    backup_dir().mkdir(parents=True, exist_ok=True)
                    (backup_dir() / "last-error.txt").write_text(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {e}\n")
                except OSError:
                    pass
            time.sleep(EVERY_SECONDS)
    t = threading.Thread(target=loop, name="kestrel-backup", daemon=True)
    t.start()
    return t
