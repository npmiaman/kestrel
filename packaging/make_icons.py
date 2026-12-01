"""Build the Kestrel desktop app icons (the pixel K) into packaging/icons/.

    python3 packaging/make_icons.py

Writes kestrel.ico (Windows) and, on macOS, kestrel.icns (needs `sips` and `iconutil`, both built in). The K is the same 5x7 grid as
vscode/media/kestrel.svg and extension/public/icon/*.png. Pure stdlib, no Pillow.
"""
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

K = ["X...X", "X..X.", "X.X..", "XX...", "X.X..", "X..X.", "X...X"]
BG, FG, CLEAR = (0x0D, 0x0D, 0x0D, 255), (255, 255, 255, 255), (0, 0, 0, 0)
OUT = Path(__file__).resolve().parent / "icons"


def png(rows: list[list[tuple]]) -> bytes:
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + b"".join(bytes(p) for p in row) for row in rows)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def k_cells(x0: int, y0: int, cell: int) -> set[tuple[int, int]]:
    return {(x0 + c * cell + dx, y0 + r * cell + dy)
            for r, row in enumerate(K) for c, ch in enumerate(row) if ch == "X"
            for dy in range(cell) for dx in range(cell)}


def square(size: int) -> list[list[tuple]]:
    """Full-bleed tile, the 16-unit grid scaled by a whole number (the extension icon). Crisp at 16/32/48."""
    s = size // 16
    on = k_cells(3 * s, 1 * s, 2 * s)
    return [[FG if (x, y) in on else BG for x in range(size)] for y in range(size)]


def rounded(size: int = 1024) -> list[list[tuple]]:
    """macOS-style: an 824px rounded tile inset 100px on a 1024 canvas (Apple's icon grid), K centred in it."""
    inset, tile, radius = 100, 824, 185
    cell = 80  # K is 400x560, leaving ~130px above/below and ~210px at the sides inside the tile
    kw, kh = 5 * cell, 7 * cell
    on = k_cells(inset + (tile - kw) // 2, inset + (tile - kh) // 2, cell)
    lo, hi = inset + radius, inset + tile - radius
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            cx, cy = min(max(x + 0.5, lo), hi), min(max(y + 0.5, lo), hi)
            d = ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) ** 0.5
            inside = inset <= x < inset + tile and inset <= y < inset + tile
            a = max(0.0, min(1.0, radius - d + 0.5)) if inside else 0.0
            if a == 0:
                row.append(CLEAR)
            else:
                r, g, b, _ = FG if (x, y) in on else BG
                row.append((r, g, b, round(255 * a)))
        rows.append(row)
    return rows


def ico(path: Path) -> None:
    images = [(s, png(square(s))) for s in (16, 32, 48, 256)]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset, entries, blobs = 6 + 16 * len(images), b"", b""
    for s, data in images:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    path.write_bytes(header + entries + blobs)


def icns(path: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        master = Path(tmp) / "master.png"
        master.write_bytes(png(rounded()))
        iconset = Path(tmp) / "kestrel.iconset"
        iconset.mkdir()
        for base in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = base * scale
                name = f"icon_{base}x{base}{'@2x' if scale == 2 else ''}.png"
                subprocess.run(["sips", "-z", str(px), str(px), str(master), "--out", str(iconset / name)],
                               check=True, capture_output=True)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(path)], check=True)
        shutil.copy(master, OUT / "kestrel-1024.png")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    ico(OUT / "kestrel.ico")
    print("wrote", OUT / "kestrel.ico")
    if sys.platform == "darwin":
        icns(OUT / "kestrel.icns")
        print("wrote", OUT / "kestrel.icns")
    else:
        print("skipped kestrel.icns (needs macOS sips/iconutil); the committed one is used")
