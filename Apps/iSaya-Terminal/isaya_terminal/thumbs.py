"""Still thumbnails for HTML previews: Chrome (headless) takes one screenshot of the page, cached as a PNG.

A thumbnail is just a picture, so the gallery no longer runs every previewed page live. The full page only runs
when you open it. Cache: thumbs/<hash of path + modified time>.png, so an edited file gets a fresh picture.
One screenshot at a time, in a background thread; until it is ready the gallery shows a placeholder.
Without Chrome (chromeprofile.find_chrome) no pictures are made; warn() is told so once per run.
"""
import hashlib
import subprocess
import threading
from urllib.parse import quote

from . import chromeprofile
from . import paths

CACHE = paths.CACHE / "thumbs"
PROFILE = paths.CACHE / "thumb-profile"  # own profile: never touches the app windows' profiles
_lock = threading.Lock()
_busy = set()
_told = []  # one "Chrome not found" note per run is enough


def _key(p):
    st = p.stat()
    return hashlib.sha1(f"{str(p).lower()}|{int(st.st_mtime)}|{st.st_size}".encode()).hexdigest()[:20]


def cached(p):
    """The cached PNG of p (a Path) as a string if one exists, else None. Never starts Chrome."""
    out = CACHE / f"{_key(p)}.png"
    return str(out) if out.is_file() else None


def get(p, pid, port, warn=None):
    """PNG bytes when ready, else None (a screenshot is started in the background). pid: the file's preview id, which
    Chrome asks /file for (the server names files by id, never by path).
    Without Chrome: warn(text) once per run (the server's health list), never a screenshot."""
    out = CACHE / f"{_key(p)}.png"
    if out.exists():
        return out.read_bytes()
    chrome = chromeprofile.find_chrome()
    if chrome is None:
        if warn is not None and not _told:
            _told.append(True)
            warn("No thumbnails for HTML previews: " + chromeprofile.missing_text())
        return None
    if str(out) not in _busy:
        _busy.add(str(out))
        threading.Thread(target=_shoot, args=(chrome, pid, out, port), daemon=True).start()
    return None


def _shoot(chrome, pid, out, port):
    try:
        with _lock:  # one Chrome at a time keeps the machine calm
            CACHE.mkdir(exist_ok=True)
            tmp = out.with_suffix(".tmp.png")
            url = f"http://127.0.0.1:{port}/file?id={quote(str(pid))}"
            chromeprofile.prune(PROFILE)  # nothing else uses this profile, and the lock means no shot is running
            subprocess.run([str(chrome), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--mute-audio",
                            f"--user-data-dir={PROFILE}", *chromeprofile.FLAGS, "--window-size=960,600", "--virtual-time-budget=2500",
                            f"--screenshot={tmp}", url], timeout=40, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if tmp.exists():
                tmp.replace(out)
                # keep the cache small: newest 200 pictures
                pics = sorted(CACHE.glob("*.png"), key=lambda f: f.stat().st_mtime)
                for old in pics[:-200]:
                    old.unlink(missing_ok=True)
    except Exception:
        pass
    finally:
        _busy.discard(str(out))
