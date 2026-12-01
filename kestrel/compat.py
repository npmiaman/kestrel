"""Settings and data locations. Kestrel is a separate project from Pigeon/Loft, so it reads only KESTREL_* settings and its own
`~/.kestrel-*` folders: it never falls back to `~/.loft`, `~/.pigeon-*` or `LOFT_*`, which belong to a Pigeon install on the same machine."""
import os
from pathlib import Path
from typing import Optional


def env(name: str, default: Optional[str] = None) -> Optional[str]:
    """KESTREL_<name>, else the default."""
    return os.environ.get("KESTREL_" + name) or default


def default_dir(new: str, old: str = "", markers: tuple[str, ...] = ()) -> Path:
    """`~/<new>`. `old` and `markers` are accepted for call-site compatibility and ignored."""
    return Path("~/" + new).expanduser()


def server_db_file(data: Path) -> Path:
    """The server's SQLite file."""
    return data / "kestrel.db"
