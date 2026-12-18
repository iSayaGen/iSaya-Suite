"""The /core/ route's file gate for every app: serves the core's own `web` folder (tokens.css, fonts/, isaya-blocks.js) and nothing else.

The folder is the `web` folder next to this module, never a guess. A path is read only when its decoded form is plain names
joined by `/` (no `..`, no leading `/`, no backslash, no `:`, no trailing dot) and its resolved file still lies inside the
folder (a link pointing out is refused). Only .css, .woff2 and .js files. Anything else gives None, which the caller answers as 404.
"""
import re
from pathlib import Path
from urllib.parse import unquote

TYPES = {".css": "text/css; charset=utf-8", ".woff2": "font/woff2", ".js": "text/javascript; charset=utf-8"}
NAME = re.compile(r"[\w-][\w.-]*(?:/[\w-][\w.-]*)*", re.ASCII)
FOLDER = Path(__file__).resolve().parent / "web"


def read(name, root=None):
    """(bytes, content type) for `name` (the part after /core/, still percent-encoded), or None. `root` is a test seam."""
    root = FOLDER if root is None else Path(root)
    name = unquote(name)
    if not NAME.fullmatch(name) or name.endswith("."):  # Windows would ignore a trailing dot or a `::$DATA`
        return None
    try:
        f = (root / name).resolve()
        if not f.is_relative_to(root.resolve()) or f.suffix not in TYPES or not f.is_file():
            return None
        return f.read_bytes(), TYPES[f.suffix]
    except (OSError, ValueError):
        return None
