r"""Makes each app's icon.ico from its icon.svg (for the shortcuts; developers only, the .ico files are in the repo):
    python Libs\isaya-core\tools\make_icons.py [--check]

Headless Chrome draws the SVG once per size (16 to 256 pixels, transparent), and the pictures go into one .ico as they are (PNG
inside ICO, which Windows 10 and 11 read at every size). Run it again after an icon.svg changed. --check only says whether each
icon.ico belongs to its icon.svg (a hash of the SVG is kept in the first picture's text chunk); exit code 1 when one does not.
Standard library only, plus Chrome to draw.
"""
import argparse
import hashlib
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

CORE = Path(__file__).resolve().parent.parent
APPS = CORE.parent.parent / "Apps"
sys.path.insert(0, str(CORE))
from isaya_core import launchkit, shortcuts  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
MARK = b"iSaya-svg"
PNG = b"\x89PNG\r\n\x1a\n"


def digest(svg):
    """The hash of an SVG that its .ico carries; line endings do not count (git may change them)."""
    return hashlib.sha256(Path(svg).read_bytes().replace(b"\r\n", b"\n")).hexdigest().encode()


def marked(png, text):
    """The PNG with a text chunk that holds `text`, right after its header chunk."""
    end = len(PNG) + 25  # IHDR: length, name, 13 bytes, checksum
    body = b"tEXt" + MARK + b"\0" + text
    return png[:end] + struct.pack(">I", len(body) - 4) + body + struct.pack(">I", zlib.crc32(body)) + png[end:]


def pictures(ico):
    """[(size, PNG bytes)] of an .ico made here. Raises ValueError for anything else."""
    data = Path(ico).read_bytes()
    zero, kind, count = struct.unpack_from("<HHH", data)
    if (zero, kind) != (0, 1):
        raise ValueError(f"{ico} is not an icon file")
    out = []
    for i in range(count):
        width, _, _, _, _, _, length, at = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        png = data[at:at + length]
        if not png.startswith(PNG) or struct.unpack(">II", png[16:24]) != (width or 256,) * 2:
            raise ValueError(f"{ico}: picture {i} is not a PNG of its stated size")
        out.append((width or 256, png))
    return out


def belongs(ico, svg):
    """True when this .ico was made from this .svg, in every size."""
    try:
        found = pictures(ico)
    except (OSError, ValueError, struct.error):
        return False
    return tuple(n for n, _ in found) == SIZES and MARK + b"\0" + digest(svg) in found[0][1]


def draw(svg, chrome):
    """{size: PNG bytes}, drawn by headless Chrome in a profile of its own."""
    text, out = Path(svg).read_text(encoding="utf-8"), {}
    with tempfile.TemporaryDirectory(prefix="isaya-icons-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        for n in SIZES:
            page, png = tmp / f"{n}.html", tmp / f"{n}.png"
            page.write_text(f"<style>*{{margin:0}}svg{{display:block;width:{n}px;height:{n}px}}</style>{text}", encoding="utf-8")
            subprocess.run([str(chrome), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                            f"--user-data-dir={tmp / 'profile'}", "--force-device-scale-factor=1",
                            "--default-background-color=00000000", f"--window-size={n},{n}", f"--screenshot={png}", page.as_uri()],
                           check=True, capture_output=True, timeout=60)
            out[n] = png.read_bytes()
            if struct.unpack(">II", out[n][16:24]) != (n, n):
                raise SystemExit(f"Chrome drew {svg} in the wrong size ({n})")
    return out


def pack(shots, text):
    """The bytes of an .ico with these PNGs; the first one carries `text`."""
    items = [(n, marked(png, text) if i == 0 else png) for i, (n, png) in enumerate(sorted(shots.items()))]
    head, at = struct.pack("<HHH", 0, 1, len(items)), 6 + 16 * len(items)
    for n, png in items:
        head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(png), at)
        at += len(png)
    return head + b"".join(png for _, png in items)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Makes each app's icon.ico from its icon.svg.")
    ap.add_argument("--check", action="store_true", help="only say whether each icon.ico belongs to its icon.svg")
    args, bad = ap.parse_args(argv), 0
    chrome = None if args.check else launchkit.find_browser()
    if not args.check and chrome is None:
        raise SystemExit("Chrome was not found: it draws the icons.")
    for folder, *_ in shortcuts.APPS:
        svg, ico = APPS / folder / "icon.svg", APPS / folder / shortcuts.ICON
        if not args.check:
            ico.write_bytes(pack(draw(svg, chrome), digest(svg)))
        fine = belongs(ico, svg)
        bad += not fine
        print(f"{folder:<16} {ico.name}: {'belongs to' if fine else 'DOES NOT belong to'} {svg.name}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
