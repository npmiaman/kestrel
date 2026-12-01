"""The Kestrel extension (Firefox build) as something Kestrel installs once and loads into every profile.

Creating a profile needs it installed first: the extension is what puts the Kestrel panel and agent in the browser, so a profile
without it is a browser with nothing to do. `status()` says where things stand, `install()` puts it in place, `require()` is the gate."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .client import HOME, KestrelError

MARK = ".kestrel-installed.json"
REPO_EXT = Path(__file__).resolve().parent.parent / "extension"  # the extension's source, inside this repo


def home() -> Path:
    return Path(os.environ.get("KESTREL_EXTENSION_HOME") or HOME / "extension")


def gate_on() -> bool:
    """The gate is on unless KESTREL_EXTENSION_GATE=off (for CI and the test-suite, never for people)."""
    return os.environ.get("KESTREL_EXTENSION_GATE", "on").lower() != "off"


def _manifest(d: Path) -> dict:
    try:
        return json.loads((d / "manifest.json").read_text())
    except (OSError, ValueError):
        return {}


def source() -> Path | None:
    """A built Firefox extension we can install from: KESTREL_EXTENSION_SRC, packaged assets, or the repo's own build."""
    for c in (os.environ.get("KESTREL_EXTENSION_SRC"), Path(__file__).parent / "ext_assets", REPO_EXT / ".output" / "firefox-mv3"):
        if c and (Path(c) / "manifest.json").exists():
            return Path(c)
    return None


def status() -> dict:
    d = home()
    m = _manifest(d)
    installed = bool(m) and (d / MARK).exists()
    return {"installed": installed, "version": m.get("version") if installed else None, "path": str(d) if installed else None,
            "required": gate_on(),  # False only with KESTREL_EXTENSION_GATE=off (CI, tests): then nothing is blocked on it
            "can_install": bool(source()) or (REPO_EXT / "package.json").exists() and bool(shutil.which("npm"))}


def install(build_if_missing: bool = True) -> dict:
    src = source()
    if not src and build_if_missing and (REPO_EXT / "package.json").exists() and shutil.which("npm"):
        try:
            subprocess.run(["npm", "run", "build:firefox"], cwd=REPO_EXT, check=True, capture_output=True, timeout=300)
        except (subprocess.SubprocessError, OSError) as e:
            raise KestrelError(500, f"Building the Kestrel extension failed: {str(e)[:200]}")
        src = source()
    if not src:
        raise KestrelError(500, "No Kestrel extension build found. Run `npm install && npm run build:firefox` in extension/, "
                               "or set KESTREL_EXTENSION_SRC to a built firefox-mv3 folder.")
    dst = home()
    tmp = dst.with_name(dst.name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp)
    (tmp / MARK).write_text(json.dumps({"at": time.time(), "from": str(src), "version": _manifest(tmp).get("version")}))
    # Tells the extension it is running inside a Kestrel profile (its pages read it with fetch(getURL('kestrel.json'))): there, the browser's traffic
    # rides the account's proxy, so it won't fetch the product website itself (the agent does that, direct). A store install has no such file.
    (tmp / "kestrel.json").write_text(json.dumps({"kestrel": True}))
    shutil.rmtree(dst, ignore_errors=True)
    tmp.replace(dst)
    return status()


def require() -> None:
    """The gate for creating a profile. Raises a 412 whose detail says what to do."""
    if gate_on() and not status()["installed"]:
        raise KestrelError(412, "Install the Kestrel extension first: `kestrel extension install` (or the Install button when adding an account). "
                               "Every profile loads it, and a new profile can't be created without it.")


def addons() -> list[str]:
    """What to pass Camoufox so the profile loads the extension."""
    s = status()
    return [s["path"]] if s["installed"] else []
