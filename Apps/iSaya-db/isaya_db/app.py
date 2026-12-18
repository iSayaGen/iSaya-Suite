"""The parts of one running app, put together: the per-run token, the page's heartbeat, and the sources opened in this run.

A source is known by its opaque id (`SourceRef.id`). The id, the resolved path and the source's adapter live in memory only,
for this run of the server. An adapter holds a path, never a connection. A full path never leaves the server: the page sees
an id, a file name and the name of its folder.
"""
import secrets
import threading
from contextlib import nullcontext
from pathlib import PureWindowsPath

from . import __version__, design, pathgate, settings as settings_module, corelink
from .adapters import open_source
from .queries import Queries
from .recent import Recent
from .source import SourceError, SourceRef

APP_NAME = "isaya-db"
CODE = ("run.py", "isaya_db/**/*.py")  # the server's code, for the fingerprint
KIND = "sqlite"
OWN_LOOK = "The app keeps its own look."
TELL = "Set $ISAYA_TERMINAL or \"apps\" in isaya-core's device.json to its folder."


def code_fingerprint(repo=settings_module.REPO):
    """The fingerprint of this code (isaya-core's launchkit). The server takes it once at start and shows it in /ping; the
    launcher compares it with its own, so a server still running older code is replaced. "" without the core: then no launcher
    runs either."""
    try:
        from isaya_core import launchkit
    except ImportError:
        return ""
    return launchkit.code_fingerprint(repo, CODE)


class App:
    def __init__(self, settings=None):
        loaded = settings is None  # settings given by a caller (tests) are used as they are; loaded ones are settled by the core
        self.settings = settings or settings_module.load()
        self.token = secrets.token_urlsafe(32)
        self._beat = threading.Lock()  # guards the fields below: every request runs in its own thread
        self._pending_open = None
        self._sources = {}  # id -> SourceRef, in the order they were opened
        self._adapters = {}  # id -> its Source
        self.runlog = None  # run.py's RunLog: where an unexpected error in a data route is written (type and place only)
        self.recent = Recent(self.settings.home)
        self.queries = Queries(self.settings.home)
        self.core, self.core_reason = corelink.load(self.settings)  # normal mode raises CoreError; quiet mode keeps the reason
        self.life = None  # the open pages, and when to stop with the last one (isaya_core.lifetime). Without the core nobody counts
        if self.core is not None:
            from isaya_core import lifetime
            self.life = lifetime.Lifetime()
        self.fingerprint = code_fingerprint()
        if loaded and self.core is not None:
            self.settings = settings_module.resolve(self.settings, self.core)
        self.design = design.Design(self.core, self.settings.terminal)

    def open(self, raw, announce=True):
        """Puts `raw` through the path gate, makes its adapter (which checks the SQLite header) and remembers both. The id;
        the next tick hands it to the page (unless announce is False). Raises GateError or SourceError; a refused file is not remembered."""
        ref = SourceRef(KIND, str(pathgate.check(raw)), {})
        source = open_source(ref)  # reads the file's header: outside the lock
        with self._beat:
            self._sources.setdefault(ref.id, ref)
            self._adapters.setdefault(ref.id, source)
            if announce:
                self._pending_open = ref.id
        self.recent.add(ref.locator)  # passed the gate and opened; never raises
        return ref.id

    def _known(self, source_id):
        """(ref, adapter) of an id opened in this run, else the one a recent entry with that id leads to (the page of a window
        that outlived a server swap still holds its old id): that path goes through open() again, so the path gate and the
        header check run. (None, None) when nothing matches or the file is refused."""
        with self._beat:
            ref, source = self._sources.get(source_id), self._adapters.get(source_id)
        if ref is not None and source is not None:
            return ref, source
        path = self.recent.find(source_id)
        if path is None:
            return None, None
        try:
            self.open(path, announce=False)  # the window that asks has it open already: no tick hands it over
        except (pathgate.GateError, SourceError):
            return None, None
        with self._beat:
            return self._sources.get(source_id), self._adapters.get(source_id)

    def adapter(self, source_id):
        """The Source of an id opened in this run (or found among the recent entries and opened again), or None."""
        return self._known(source_id)[1]

    def sources(self):
        """[{id, name, folder}]: the file's name and its folder's name, never the full path."""
        with self._beat:
            refs = list(self._sources.values())
        out = []
        for ref in refs:
            path = PureWindowsPath(ref.locator)
            out.append({"id": ref.id, "name": path.name, "folder": path.parent.name})
        return out

    def tick(self, page=None):
        """One heartbeat of the page with this id: the window counts as alive. `open` is a pending source id, handed out once."""
        if self.life:
            self.life.seen(page)
        with self._beat:
            pending, self._pending_open = self._pending_open, None
        return {"open": pending}

    def ping(self):
        """What the launcher may know without a token: whose server this is, which code it runs (the fingerprint taken at start)
        and how its pages are (lifetime.ping)."""
        return {"app": APP_NAME, "code": self.fingerprint, **(self.life.ping() if self.life else {"since_poll": None})}

    def bye(self, page=None, where=None):
        """The page with this id is closing (or reloading). It never counts for another window.
        `where`: the window's place as it closed (isaya_core.windowplace), kept for the next window; anything that is not a place
        is ignored."""
        if self.life:
            self.life.bye(page)
        if where is not None and self.core is not None:
            from isaya_core import windowplace
            try:
                windowplace.save(self.settings.home, windowplace.clean(where))
            except ValueError:
                pass

    def work(self):
        """`with app.work():` around a save: the server never stops inside it."""
        return self.life.work() if self.life else nullcontext()

    def quit(self, stop):
        """Finish the running saves, then stop(), from another thread: the request that asks is answered first."""
        if self.life:
            return self.life.quit(stop)
        threading.Thread(target=stop, daemon=True).start()

    def status(self):
        with self._beat:
            count = len(self._sources)
        return {"app": APP_NAME, "version": __version__, "sources": count, "reasons": list(self.settings.reasons),
                "terminal": self.terminal_status(), "look": self.look_status()}

    def look_status(self):
        """{ok, reason} for the default look read from the core's tokens.css; the reason is one line without a path."""
        if self.core is None:
            return {"ok": False, "reason": self.core_reason}
        return {"ok": self.design.default is not None, "reason": self.design.default_error}

    def terminal_status(self):
        """{found, reason} for the page: whether the Terminal's folder is there, else one line without a path. The design itself
        comes from the core (live server, else the Terminal's design.json), so the reason only says what the app falls back to."""
        if self.core is None:
            return {"found": False, "reason": f"{self.core_reason} {OWN_LOOK}"}
        folder = self.settings.terminal
        if folder is None:
            return {"found": False, "reason": f"No iSaya Terminal folder was found. {OWN_LOOK} {TELL}"}
        if not folder.is_dir():
            return {"found": False, "reason": f"iSaya Terminal was not found in the folder that is set. {OWN_LOOK} {TELL}"}
        return {"found": True, "reason": ""}
