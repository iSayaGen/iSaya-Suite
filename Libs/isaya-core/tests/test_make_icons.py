"""tools/make_icons.py: the .ico format, and that the icons in the repo belong to their SVGs. Chrome is never started."""
import importlib.util
import struct
import zlib
from pathlib import Path

import pytest

from isaya_core import shortcuts

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("make_icons_under_test", ROOT / "tools" / "make_icons.py")
icons = importlib.util.module_from_spec(spec)
spec.loader.exec_module(icons)


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def png(n):
    rows = b"".join(b"\0" + b"\0" * 4 * n for _ in range(n))
    return icons.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def test_an_icon_belongs_to_its_svg_until_that_changes(tmp_path):
    svg, ico = tmp_path / "icon.svg", tmp_path / "icon.ico"
    svg.write_bytes(b"<svg>\n</svg>")
    ico.write_bytes(icons.pack({n: png(n) for n in icons.SIZES}, icons.digest(svg)))
    assert [n for n, _ in icons.pictures(ico)] == list(icons.SIZES) and icons.belongs(ico, svg)
    svg.write_bytes(b"<svg>\r\n</svg>")  # git may change the line endings
    assert icons.belongs(ico, svg)
    svg.write_bytes(b"<svg>new</svg>")
    assert not icons.belongs(ico, svg) and not icons.belongs(tmp_path / "none.ico", svg)


def test_not_an_icon(tmp_path):
    f = tmp_path / "x.ico"
    f.write_bytes(b"\x00" * 40)
    with pytest.raises(ValueError):
        icons.pictures(f)


@pytest.mark.parametrize("folder", [a[0] for a in shortcuts.APPS])
def test_the_icons_in_the_repo_are_up_to_date(folder):
    app = icons.APPS / folder
    if not (app / "icon.svg").is_file():
        pytest.skip("outside the iSaya-Suite repo")
    assert icons.belongs(app / shortcuts.ICON, app / "icon.svg"), "run tools\\make_icons.py"
