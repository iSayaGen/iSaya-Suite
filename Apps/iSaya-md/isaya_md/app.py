"""The parts of one running app, put together. The per-run token and the page's heartbeat live here. Which pages are open, and when
the server stops with the last of them, is isaya-core's lifetime (`App.life`)."""
import os
import secrets
import threading

from isaya_core import comments, launchkit, lifetime
from isaya_core import windowplace as place
from isaya_core.ids import file_id, path_key as key

from . import __version__, access, activity, design, files, index, newfile, pins, corelink, settings as settings_module, terminal as terminal_module, visits

APP_NAME = "isaya-md"
LATER_SHOWN = 200  # the most Later notes /api/later sends
MAX_CHANGES = 300  # the longest list of changed files sent at once; "more" says how many were left out
CODE = ("run.py", "isaya_md/**/*.py")  # the server's code, for the fingerprint
POPOUT = "popout-"  # the page id of a pop-out window starts with this (static/js/store.js)
EDIT_GRACE = 2.0  # seconds: an edit event is written right after the file, so its time can be a little off the file's


def code():
    """The fingerprint of this code: the server shows it in /ping, and the launcher replaces a server that has another one."""
    return launchkit.code_fingerprint(settings_module.REPO, CODE)


class App:
    """The app's state in one place: settings, the Terminal link, the file index, comments, pins and visits."""
    def __init__(self, settings=None, core=None):
        """run.py passes the settings and the core it loaded once (settings already settled by the core). Left out (tests): the
        core is loaded here, and loaded settings are settled by it; settings given without a core are used as they are. The app
        never runs without the core: a missing or wrong one raises core_boot.CoreError."""
        given = settings is not None
        settings = settings or settings_module.load()
        if core is None:
            core = corelink.load(settings, quiet=False)[0]
        self.settings = settings if given else settings_module.resolve(settings, core)
        self.terminal = terminal_module.load(self.settings.terminal, core)
        self.activity = activity.Activity()
        self.index = index.Index(self.settings, self.terminal, touched=self._touched)
        self.design = design.Design(self.terminal)
        self.visits = visits.Visits(self.settings.home)
        folder, why = comments.data_home()
        self.pins = comments.Comments(folder, why=why)  # isaya-core's comment store (comments.json in the shared data folder)
        self.seeker = pins.Seeker(self.pins, self.index.current, self._saved_text, self._list_is_whole)
        self.token = secrets.token_urlsafe(32)
        self.life = lifetime.Lifetime()  # the open pages; `run.py serve --stop-with-window` lets it stop the server
        self.code = code()  # taken once: the code this server runs, whatever the files say later
        self._beat = threading.Lock()  # guards the field below: every request runs in its own thread
        self._pending_open = None

    @property
    def max_bytes(self):
        return self.terminal.core.walk.MAX_BYTES

    @property
    def conflicts(self):
        """Where Keep mine puts the version it found on disk: in the data folder, never next to the user's file."""
        return self.settings.home / "conflicts"

    def tick(self, page=None):
        """One heartbeat of the page with this id. The window counts as alive first, because reading the design can take a moment.
        The pending id is taken last, so an error above cannot lose it."""
        self.life.seen(page)
        snapshot = self.index.current()
        design, rev = self.design.now(), snapshot.rev
        self.visits.touch()
        self._read_activity()
        self.seeker.notice(snapshot)
        with self._beat:
            pending, self._pending_open = self._pending_open, None
        # `changes` moves when who changed what could have moved (an edit line arrived, or a look was recorded): the page asks again
        # `pins` moves when comments.json changed, also when another program changed it, and when a search for moved files has ended
        return {"design": design, "rev": rev, "open": pending, "changes": self.visits.version + self.activity.version,
                "pins": self.pins.version() + self.seeker.finished, "later": self.terminal.later_stamp()}

    def _read_activity(self):
        """Takes in what the Terminal's log added. True when agents can be told apart: the Terminal is found and there is a log.
        Otherwise everything counts as the person's own, which is a calm state."""
        return self.activity.refresh(self.terminal.events_log())

    def _touched(self):
        """The Markdown files agents wrote, for the Tree's "Other folders"."""
        self._read_activity()
        return self.activity.paths()

    def changes(self):
        """Which listed files are new to the person, and who changed them. Only files of the list ever appear here."""
        snapshot = self.index.current()
        agents = self._read_activity()
        session = self.visits.session()
        rows, by_agent = [], []
        for f in snapshot.files:
            if f.get("hidden"):
                continue
            k = key(f["path"])
            if agents and self.activity.last_edit(k) >= f["mtime"] - EDIT_GRACE:
                by_agent.append(f["id"])  # the newest change of this file came from an agent, new to the person or not
            new, since = self.visits.changed(k, f["mtime"])
            if new:
                by = "agent" if agents and self.activity.last_edit(k) > (since or 0) else "you"
                rows.append((f["mtime"], f["id"], by))
        rows.sort(reverse=True)
        return {"base": session["base"], "agents": agents, "by_agent": by_agent, "more": max(0, len(rows) - MAX_CHANGES),
                "changed": [{"id": i, "by": by, "mtime": m} for m, i, by in rows[:MAX_CHANGES]]}

    def start(self):
        """What the page needs to decide whether to open Pick up by itself. Handed out once per session, then None."""
        return self.visits.take_start()

    def visit(self, row, real):
        """The person was shown this file. The mtime is read from the disk now, so what they saw is never older than the list."""
        try:
            mtime = max(row["mtime"], os.stat(real).st_mtime)
        except OSError:
            mtime = row["mtime"]
        self.visits.look(key(row["path"]), mtime)

    # ---- pins

    def _list_is_whole(self, snapshot):
        """True when every source was really looked at. Otherwise a file missing from the list says nothing about the file:
        without the project list, every project's files are missing, and they have not gone anywhere."""
        return (self.terminal.found and snapshot.projects.state == "on" and not snapshot.truncated
                and not any(s.get("missing") or s.get("refused") for s in snapshot.sources))

    def _saved_text(self, row):
        """What a listed file holds on disk, or None."""
        try:
            _, real = access.check(self.index, row["path"])
            return files.read(real, self.max_bytes)["text"]
        except (access.Refused, files.Answer):
            return None

    def pinned_row(self, path, block):
        """The listed row of a file a pin goes on. The block must be in the saved file: a page can be behind the disk, and an
        anchor is only ever made from saved text."""
        row, real = access.check(self.index, path)
        text = files.read(real, self.max_bytes)["text"]
        if not comments.contains(comments.normalise(text), comments.normalise(block)):
            raise files.Answer(409, "changed", "This block is not in the saved file any more. Choose it again.")
        return row

    def pin_notices(self):
        """Lines for the person: a store that was kept aside, or could not be read."""
        aside = [f"comments.json could not be understood. It was kept as {name}, and comments started empty." for name in self.pins.data()["aside"]]
        return [*aside, *(t for t in (self.pins.trouble, self.seeker.trouble) if t)]

    def pins_view(self):
        """All pins for the page, by file id, with the lost ones apart. Lost is worked out here and never stored, and it needs a
        list that can be trusted: until then those pins are only counted as waiting."""
        snapshot = self.index.current()
        whole = self._list_is_whole(snapshot)
        data = self.pins.data()
        listed, lost, waiting = {}, [], 0
        for k, entry in data["files"].items():
            row = snapshot.by_key.get(k)
            if row is not None:
                listed[row["id"]] = entry["pins"]
            elif whole:
                near = [r["id"] for r in self.seeker.unclear.get(k, ()) if key(r["path"]) in snapshot.by_key]
                lost.append({"group": file_id(entry["path"]), "path": entry["path"], "name": os.path.basename(entry["path"]), "pins": entry["pins"], "near": near})
            else:
                waiting += len(entry["pins"])
        return {"files": listed, "lost": lost, "waiting": waiting, "searching": self.seeker.searching, "notices": self.pin_notices(), "aside": bool(data["aside"])}

    def new_offers(self):
        """What + New may offer: templates, homes and the groups of the Later inbox."""
        return newfile.offers(self.settings, self.terminal, self.index.current())

    def new_file(self, template, title, home):
        return newfile.create(self, template, title, home)

    def idea(self, text, key):
        """Parks an idea in the Terminal's Later inbox. `key` is a group this app offered. Returns "" or why it did not work."""
        text = " ".join(str(text).split())
        group = next((i for i in newfile.ideas(self.settings, self.index.current()) if i["key"] == key), None)
        if group is None:
            return None
        return self.terminal.later_add(text, group["value"])

    def later_view(self):
        """The open notes of the Terminal's Later inbox for Pick up: {available, items: [{id, text, group, ts}]}, newest first, at most
        LATER_SHOWN. `group` is the last folder name of the note's project, or General; the full path never leaves here."""
        items = self.terminal.later_open()
        if items is None:
            return {"available": False, "items": []}
        def ts(i):
            return i["ts"] if isinstance(i.get("ts"), (int, float)) and not isinstance(i.get("ts"), bool) else 0
        out = []
        for i in sorted(items, key=ts, reverse=True)[:LATER_SHOWN]:
            project = i.get("project") if isinstance(i.get("project"), str) else ""
            name = project.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
            out.append({"id": i["id"], "text": i["text"], "group": name or "General", "ts": ts(i)})
        return {"available": True, "items": out}

    def ping(self):
        """What the launcher may know without a token: whose server this is, which code it runs and how its pages are
        (lifetime.ping). `popout_only` (only when true): the main window is closed and a pop-out is still open."""
        answer, pages = {"app": APP_NAME, "code": self.code, **self.life.ping()}, self.life.pages()
        return {**answer, "popout_only": True} if pages and all(p.startswith(POPOUT) for p in pages) else answer

    def bye(self, page=None, where=None):
        """The page with this id is closing (or reloading).
        `where`: the main window's place as it closed (isaya_core.windowplace), kept for the next window; anything that is not a place is ignored."""
        self.life.bye(page)
        self.visits.save()  # the server may stop in a moment: "since your last visit" starts here
        if where is not None:
            try:
                place.save(self.settings.home, place.clean(where))
            except ValueError:
                pass

    def request_open(self, file_id):
        """The next tick hands this id to the page, once."""
        with self._beat:
            self._pending_open = file_id

    def status(self):
        snapshot = self.index.current()
        projects = snapshot.projects
        reasons = [*self.settings.reasons, self.terminal.reason, projects.reason, *snapshot.reasons, *self.pin_notices()]
        if snapshot.truncated:
            reasons.append("The file limit was reached: some files are not listed.")
        return {"version": __version__,
                "terminal": {"found": self.terminal.found, "reason": self.terminal.reason},
                "projects": {"state": projects.state, "reason": projects.reason},
                "files": len(snapshot.files), "truncated": snapshot.truncated, "sources": list(snapshot.sources),
                "reasons": [r for r in reasons if r]}
