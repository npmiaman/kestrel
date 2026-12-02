# PyInstaller spec for the Kestrel desktop app.
#   uv sync --extra desktop --extra build
#   uv run pyinstaller packaging/kestrel.spec --noconfirm
# The Camoufox browser itself (~1.3 GB) is not bundled: the app downloads it on first run.
import sys
from PyInstaller.utils.hooks import collect_all

datas, binaries, hidden = [("../kestrel/ui.html", "kestrel"), ("../kestrel/viewer.html", "kestrel"), ("../kestrel/templates", "kestrel/templates"),
                            ("../kestrel/agent/assets", "kestrel/agent/assets")], [], []  # Kestrel's content script + shim
import os
if os.path.isdir("../kestrel/web_ui"):  # the Next.js UI, built beforehand with `npm run build` in web/
    datas.append(("../kestrel/web_ui", "kestrel/web_ui"))
for pkg in ("camoufox", "playwright", "fpgen", "language_tags", "ua_parser", "uvicorn", "webview"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d; binaries += b; hidden += h

a = Analysis(["../kestrel/__main__.py"], pathex=[".."], datas=datas, binaries=binaries,
             hiddenimports=hidden + ["kestrel.server", "kestrel.desktop", "kestrel.runner", "kestrel.engine", "kestrel.session", "kestrel.control", "kestrel.agent.attach",
                                     "kestrel.agent.agent", "kestrel.agent.ops", "kestrel.agent.rotate", "kestrel.agent.runner"],
             excludes=["tkinter", "matplotlib", "pytest"])
pyz = PYZ(a.pure)
# The pixel K (regenerate with `python3 packaging/make_icons.py`). Windows uses the .ico; macOS the .icns on the .app bundle.
ICONS = os.path.join(SPECPATH, "icons")
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Kestrel", console=sys.platform.startswith("linux"),
          icon=os.path.join(ICONS, "kestrel.icns" if sys.platform == "darwin" else "kestrel.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="Kestrel")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="Kestrel.app", bundle_identifier="app.kestrel.desktop", icon=os.path.join(ICONS, "kestrel.icns"),
                 info_plist={"NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0"})
