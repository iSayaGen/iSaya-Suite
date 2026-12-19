r"""The cheat sheet: which commands each installed mod has, every variation with its own explanation (docs/cheatsheet.md).

One Markdown file per harness in the shared data folder, `harness\<harness>\cheatsheet.md`: the person's own file, never in a repo
(isaya-core refuses a data folder inside one). One section per mod: `## Name (mod id)`, a sentence or two, then a table
"| `command [option \\| option]` | what it does, with each option |" and how to uninstall it. At the end "## When to use what", one
line per mod. Any other text in the file is the person's and stays as it is.

One way for every mod: a small model writes the section from the mod's own texts, and it is checked here (clean) before it is saved.
A section without a marker, or one whose text was changed by hand, is the person's ("you"): never touched again.
A section written here carries a marker line, `<!-- iSaya: ai 2.0.0 1a2b3c4d5e6f -->`: source, the mod's version, a hash of the text.
The lines of "When to use what" that were written here are named in one marker below its heading: `<!-- iSaya: timer@kit 1a2b3c4d5e6f -->`,
mod id and hash of the line, one pair after the other (a marker of its own line stays hidden when the file is shown).

An uninstalled mod leaves the sheet (Keeper._left): what iSaya wrote goes by itself, the person's own text only after their click.
"Uninstalled" means: this device had it (CACHE\cheatsheet\seen.json) and the harness's list, read without a problem, has not had it
for GONE seconds. The data folder can be shared by several devices, and a mod of another device is none of this one's business.

  Sheet       reads and changes one harness's file; the only writer of it
  Keeper      decides what is missing and gets it written: the note the hook hands to one session, the drafts that come back
  choice()    the person's answer to "keep it up to date by itself?": True, False, or None while nobody was asked

How an entry gets written (decision 0022): the Keeper gives the harness the mods' texts (provider.cheat_prepare) and leaves a
note, CACHE\cheatsheet\note.json. The hook of the next session takes it (renamed to taken.json, so only one session gets it) and
passes its one line on; a small model answers with a draft in <isaya-cheatsheet> tags, the Keeper finds it
(provider.cheat_drafts), checks it and saves it. Nothing is waiting: no file, no cost.
"""
import contextlib
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

from isaya_core import places, store

FORMAT = 1
NAME, LOCK = "cheatsheet.md", "cheatsheet.lock"
TOP = f"---\nformat: {FORMAT}\n---\n\n# Cheat sheet\n\nYour mods and their commands. Change anything you like: a section you changed is never overwritten.\n"
TAG = re.compile(r"<isaya-cheatsheet>\s*(.*?)\s*</isaya-cheatsheet>", re.S)
HEAD = re.compile(r"##[ \t]+(.*?)[ \t]*\(([^()\s]+)\)[^()]*$")
TIPS = "## When to use what"
TIP = re.compile(r"[-*] (.*?):?[ \t]*`(/[^`]+)`")  # "- Long wait while Claude works: `/breathe box`"
TIP_MARK = re.compile(r"<!-- iSaya:((?: \S+ [0-9a-f]{12})+) -->[ \t]*$")
WHEN = re.compile(r"When to use:[ \t]*(.+?):?[ \t]*`(/[^`]+)`[ \t]*$")  # the same in a draft
NOT_ABOUT = ("|", "<!--", "When to use:", "Uninstall:")
MARK = re.compile(r"<!-- iSaya: (ai) (\S+) ([0-9a-f]{12}) -->[ \t]*$")
MAX_ROWS, MAX_CMD, MAX_TEXT, MAX_ABOUT, MAX_WHEN = 120, 300, 260, 400, 100
BATCH = 4        # mods per helper run
EXPIRES = 20 * 60  # seconds a taken note may wait for its draft
GONE = 60        # seconds a mod must be gone before it counts as uninstalled (an update takes it away for a moment)
TRIES = 2        # runs without a usable draft before only the button is left
SETTINGS = "iSaya-Terminal.json"


# ---------- text: sections, rows, checking a draft ----------
def cells(line):
    r"""The cells of one table line; "\|" inside a cell is a literal pipe."""
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def rows(lines):
    """[{cmd, desc}] from table lines that start with a command in backticks."""
    out = []
    for line in lines:
        if line.startswith("| `"):
            got = cells(line)
            if len(got) >= 2:
                out.append({"cmd": got[0].replace("`", ""), "desc": got[-1]})
    return out


CHOICES = re.compile(r"^(.*\S)\s+(?:\[([^\[\]]*\|[^\[\]]*)\]|<([^<>]*\|[^<>]*)>|([^\s\[\]<>|]+(?:\|[^\s\[\]<>|]+)+))$")


def split(cmd):
    """A command and the options it ends with: "/timer [8h | off]" -> ("/timer", ["8h", "off"]). Also "<on | off>" (one is needed) and
    the plain "on|off". Without choices: (cmd, [])."""
    m = CHOICES.match(cmd)
    options = [o.strip() for o in (m[2] or m[3] or m[4]).split("|")] if m else []
    return (m[1], [o for o in options if o]) if m else (cmd, [])


def digest(body):
    """The marker's hash: spaces at line ends, empty lines around the text and the kind of line ending do not count."""
    text = "\n".join(ln.rstrip() for ln in body.strip().splitlines())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def sections(text):
    """[(start line, end line, entry)] for every "## Name (id)" section. An entry: {id, name, by, version, about, cmds, when}.
    when: the draft's "When to use:" line as (situation, command), or None."""
    lines, out = text.splitlines(), []
    heads = [i for i, ln in enumerate(lines) if ln.startswith("## ") or ln.startswith("# ")]
    for n, i in enumerate(heads):
        m = HEAD.match(lines[i])
        if not m:
            continue
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        body = lines[i + 1:end]
        mark = MARK.match(body[0]) if body else None
        ours = bool(mark) and digest("\n".join(body[1:])) == mark[3]
        about = [ln for ln in (body[1:] if mark else body) if ln.strip() and not ln.startswith(NOT_ABOUT)]
        when = next((w for w in map(WHEN.match, body) if w), None)
        out.append((i, end, {"id": m[2], "name": m[1], "by": mark[1] if ours else "you", "version": mark[2] if ours else "",
                             "about": about[0].strip() if about else "", "cmds": rows(body), "when": (when[1], when[2]) if when else None}))
    return out


def tips(lines):
    """The lines of "## When to use what": (start, end, [(line number, mod id, command)]), or None without one.
    The id is "" for a line the person wrote or changed."""
    start = next((i for i, ln in enumerate(lines) if ln.strip() == TIPS), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith(("## ", "# "))), len(lines))
    marks = [w for ln in lines[start + 1:end] for m in [TIP_MARK.match(ln)] if m for w in m[1].split()]
    ours = dict(zip(marks[1::2], marks[::2]))  # hash -> mod id
    return start, end, [(i, ours.get(digest(lines[i]), ""), m[2]) for i in range(start + 1, end) for m in [TIP.match(lines[i])] if m]


def mark_tips(lines, ours):
    """Write the marker below the heading again. ours: [(mod id, line)]."""
    start, end, _ = tips(lines)
    lines[start + 1:end] = [ln for ln in lines[start + 1:end] if not TIP_MARK.match(ln)]
    if ours:
        lines.insert(start + 1, "<!-- iSaya: " + " ".join(f"{i} {digest(ln)}" for i, ln in ours) + " -->")


def tips_of(lines, entry):
    """[(line number, written here?)] of one mod: its line written here, and the person's own lines that start with one of its commands."""
    got, words = tips(lines), {c["cmd"].split(" ")[0] for c in entry["cmds"]}
    return [(i, bool(mid)) for i, mid, cmd in (got[2] if got else []) if (mid == entry["id"] if mid else cmd.split(" ")[0] in words)]


def theirs(lines, entry):
    """Is any of this mod's text the person's own?"""
    return entry["by"] == "you" or any(not ours for _, ours in tips_of(lines, entry))


def _plain(text, limit):
    """One line of plain text: no HTML, no links, no pictures, no code marks."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", str(text))
    text = re.sub(r"<[^>]*>|https?://\S+", "", text)
    text = " ".join("".join(c if c.isprintable() else " " for c in text).replace("`", "").split()).strip("<> ")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def clean(block, mod_id, known):
    """A draft as (name, body, tip) that may be saved, or None when it is not about this mod. tip: the line for
    "When to use what", or "".
    Only plain text gets through, and only commands whose first word `known(word)` confirms: a model can invent one."""
    got = next((e for _, _, e in sections(block) if e["id"] == mod_id), None)
    if got is None:
        return None
    seen, table = set(), []
    for r in got["cmds"]:
        cmd = " ".join("".join(c for c in r["cmd"] if c.isprintable()).split())
        word = cmd.split(" ")[0]
        if not re.fullmatch(r"/[A-Za-z0-9][\w:.-]*", word) or len(cmd) > MAX_CMD or cmd in seen or not known(word):
            continue
        seen.add(cmd)
        table.append("| `" + cmd.replace("|", "\\|") + "` | " + _plain(r["desc"], MAX_TEXT).replace("|", "\\|") + " |")
    about = _plain(got["about"], MAX_ABOUT)
    if got["cmds"] and not table:
        return None  # it had commands and none was real: not worth saving
    name = _plain(got["name"], 60).replace("(", "").replace(")", "").lstrip("# ") or mod_id.split("@")[0]
    body = "\n".join(([about, ""] if about else []) + (["| Command | What it does |", "|---|---|", *table[:MAX_ROWS]] if table else []))
    tip = ""
    if got["when"]:
        when, cmd = _plain(got["when"][0], MAX_WHEN).rstrip(":"), _plain(got["when"][1], 80)
        if when and cmd.split(" ")[0] in {c.split(" ")[0] for c in seen}:
            tip = f"- {when}: `{cmd}`"
    return name, body.strip(), tip


def newer(a, b):
    """True when version a is newer than b. Versions that are not numbers: True when they differ."""
    try:
        return [int(x) for x in a.split(".")] > [int(x) for x in b.split(".")]
    except ValueError:
        return a != b


# ---------- the file ----------
class Sheet:
    """One harness's cheat sheet. `folder`: the shared data folder (asked for at each use, so a later setup is noticed)."""

    def __init__(self, harness, folder=None):
        self.harness, self._folder = harness, folder
        self._cache = (None, {})

    def path(self):
        """Raises places.PlacesError when there is no data folder."""
        root = Path(self._folder) if self._folder else places.data_folder()
        return root / "harness" / self.harness / NAME

    def entries(self):
        """{mod id: entry, with `theirs`: some of its text is the person's own}. {} when the file is missing or cannot be read (display only)."""
        try:
            f = self.path()
            st = f.stat()
            key = (str(f), st.st_mtime_ns, st.st_size)
            if self._cache[0] != key:
                text = f.read_text(encoding="utf-8-sig")
                lines = text.splitlines()
                self._cache = (key, {e["id"]: {**e, "theirs": theirs(lines, e)} for _, _, e in sections(text)})
            return self._cache[1]
        except (OSError, ValueError, places.PlacesError):
            return {}

    def put(self, mod_id, version, name, body, tip=""):
        """Write or replace one mod's section, and its line in "When to use what". False when the person has their own section for it
        (nothing is changed). StoreError / PlacesError when it could not be saved."""
        version = re.sub(r"\s+", "-", str(version)) or "0"
        block = [f"## {name} ({mod_id})", f"<!-- iSaya: ai {version} {digest(body)} -->", *body.splitlines(), ""]
        with self._change() as lines:
            have = sections("\n".join(lines))
            found = next((s for s in have if s[2]["id"] == mod_id), None)
            if found and found[2]["by"] == "you":
                return False
            if found:
                lines[found[0]:found[1]] = block
            else:  # after the last mod; "When to use what" stays below the mods
                got = tips(lines)
                at = have[-1][1] if have else got[0] if got else len(lines)
                lines[at:at] = ["", *block] if at and lines[at - 1].strip() else block
            self._tip(lines, mod_id, tip, new=not found)
        return True

    @staticmethod
    def _tip(lines, mod_id, tip, new):
        """The mod's line in "When to use what". One the person wrote, changed or took out is left as it is."""
        entry = next(e for _, _, e in sections("\n".join(lines)) if e["id"] == mod_id)
        mine = tips_of(lines, entry)
        if not tip or any(not ours for _, ours in mine) or not (mine or new):
            return
        if tips(lines) is None:
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ["", TIPS]
        start, _, have = tips(lines)
        ours = [(mid, lines[i]) for i, mid, _ in have if mid and mid != mod_id]
        if mine:
            lines[mine[0][0]] = tip
        else:
            lines.insert(have[-1][0] + 1 if have else start + 1, tip)
        mark_tips(lines, [*ours, (mod_id, tip)])

    def remove(self, mod_id, own=False):
        """Take one mod out: its section and its lines in "When to use what". False when some of that is the person's own text and
        `own` (they said so) is not set; then nothing is changed."""
        with self._change() as lines:
            found = next((s for s in sections("\n".join(lines)) if s[2]["id"] == mod_id), None)
            if not found:
                return True
            if theirs(lines, found[2]) and not own:
                return False
            drop = {*range(found[0], found[1]), *(i for i, _ in tips_of(lines, found[2]))}
            lines[:] = [ln for i, ln in enumerate(lines) if i not in drop]
            got = tips(lines)
            if got:
                mark_tips(lines, [(mid, lines[i]) for i, mid, _ in got[2] if mid])
                start, end, _ = tips(lines)
                if not any(ln.strip() for ln in lines[start + 1:end]):
                    del lines[start:end]  # no line left
        return True

    @contextlib.contextmanager
    def _change(self):
        """The file's lines, to be changed in place: read under the lock, saved whole when they changed."""
        f = self.path()
        f.parent.mkdir(parents=True, exist_ok=True)
        with store.locked(f.parent / LOCK, "cheat sheet"):
            raw = store._read_bytes(f)
            try:
                text = TOP if raw is None else raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise store.StoreError("The cheat sheet is not UTF-8 text. Nothing was changed.") from None
            lines = text.splitlines()
            before = list(lines)
            yield lines
            if lines != before:
                _write(f, ("\r\n" if "\r\n" in text else "\n").join(lines).rstrip() + "\n")


def _write(f, text):
    """The whole file or the old one, never half."""
    tmp = f.with_name(f"{f.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        for attempt in range(store.RETRIES):
            try:
                return os.replace(tmp, f)
            except PermissionError:
                if attempt == store.RETRIES - 1:
                    raise
                time.sleep(store.RETRY_SLEEP)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise store.StoreError(f"{f.name} could not be saved ({e.__class__.__name__}). Nothing was changed.") from None


# ---------- the person's choice ----------
def choice(folder=None):
    """True / False: the answer to "keep it up to date by itself?". None: not answered yet (or no data folder)."""
    try:
        root = Path(folder) if folder else places.data_folder()
        got = json.loads((root / "settings" / SETTINGS).read_text(encoding="utf-8-sig")).get("cheatsheet_auto")
        return got if isinstance(got, bool) else None
    except (OSError, ValueError, AttributeError, places.PlacesError):
        return None


def choose(on, folder=None):
    """Save the answer. Other settings in the file are kept. StoreError / PlacesError when it could not be saved."""
    root = (Path(folder) if folder else places.data_folder()) / "settings"
    root.mkdir(parents=True, exist_ok=True)
    with store.locked(root / "iSaya-Terminal.lock", "settings"):
        data = store.read_strict(root / SETTINGS, {})
        store.write_whole(root / SETTINGS, {**data, "format": 1, "cheatsheet_auto": bool(on)})


# ---------- what is missing, and getting it written ----------
class Keeper:
    """Keeps one harness's sheet complete. tick() runs every few seconds in the server; it never raises for a normal problem."""

    def __init__(self, provider, cache, sheet=None, folder=None, clock=time.time):
        self.provider, self.dir, self.clock, self._folder = provider, Path(cache) / "cheatsheet", clock, folder
        self.sheet = sheet or Sheet(provider.name, folder)
        self.lock = threading.Lock()
        self.problem = ""
        self._since = {}  # mod id -> when it was first seen gone

    note = property(lambda self: self.dir / "note.json")
    taken = property(lambda self: self.dir / "taken.json")
    tries = property(lambda self: self.dir / "tries.json")
    seen = property(lambda self: self.dir / "seen.json")  # the mods this device has or had, until their text is dealt with

    def missing(self):
        """Installed, switched-on mods without an entry, or with one written here for an older version."""
        have = self.sheet.entries()
        return [m for m in self.provider.mods() if m["enabled"] and (
            m["id"] not in have or (have[m["id"]]["by"] != "you" and newer(m["version"], have[m["id"]]["version"])))]

    def state(self):
        """What the Mods panel shows."""
        try:
            path, why = str(self.sheet.path()), self.problem
        except places.PlacesError as e:
            return {"auto": None, "missing": [], "waiting": False, "file": "", "problem": str(e)}
        tired = store.read_lenient(self.tries, {})
        names = [m["id"].split("@")[0] for m in self.missing()]
        return {"auto": choice(self._folder), "missing": names, "gone": [{"id": i, "name": i.split("@")[0]} for i in self.gone()], "waiting": self.taken.exists(), "file": path, "problem": why,
                "button": any(tired.get(self._key(m), 0) >= TRIES for m in self.missing())}

    @staticmethod
    def _key(m):
        return f"{m['id']} {m['version']}"

    def tick(self):
        with self.lock:
            try:
                self._left()
                self._collect()
                self._offer()
                self.problem = ""
            except places.PlacesError:
                pass  # no data folder yet: state() says so
            except (store.StoreError, OSError) as e:
                self.problem = str(e)

    def gone(self):
        """Uninstalled mods that still have an entry. [] while the harness's list cannot be read."""
        have = self.sheet.entries()
        return [i for i in self._uninstalled() if i in have]

    def _uninstalled(self):
        here, now = self.provider.installed(), self.clock()
        if here is None:
            return []
        seen = store.read_lenient(self.seen, [])
        left = [i for i in (seen if isinstance(seen, list) else []) if isinstance(i, str) and i not in here]
        self._since = {i: self._since.get(i, now) for i in left}
        return [i for i in left if now - self._since[i] >= GONE]

    def _left(self):
        """Notice what is installed, and take out what iSaya wrote about a mod that is gone. Text of the person's own waits for drop()."""
        here = self.provider.installed()
        if here is None:
            return
        have = self.sheet.entries()
        done = {i for i in self._uninstalled() if i not in have or (not have[i]["theirs"] and self.sheet.remove(i))}
        self._remember(here, done)

    def _remember(self, here, done):
        old = store.read_lenient(self.seen, [])
        new = sorted({*(i for i in old if isinstance(i, str)), *here} - set(done))
        if new != old:
            self.dir.mkdir(parents=True, exist_ok=True)
            store.write_whole(self.seen, new)

    def drop(self, mod_id, remove):
        """The person's answer about their own text on an uninstalled mod: take it out, or keep it and do not ask again.
        False when that mod is not one of those (any more)."""
        with self.lock:
            if mod_id not in self.gone():
                return False
            if remove:
                self.sheet.remove(mod_id, own=True)
            self._remember((), {mod_id})
            return True

    def _put(self, m, got):
        """Save one checked entry; how to uninstall the mod comes from the harness, not from a model."""
        name, body, tip = got
        how = self.provider.uninstall(m["id"])
        self.sheet.put(m["id"], m["version"], name, body + (f"\n\nUninstall: `{how}`" if how else ""), tip)

    def _collect(self):
        """Drafts that came back since a session took the note (or the button was pressed)."""
        if not self.taken.exists():
            return
        since = self.taken.stat().st_mtime
        job = store.read_lenient(self.taken, {})
        asked = job.get("mods") if isinstance(job, dict) else None
        want = {m["id"]: m for m in self.missing() if m["id"] in (asked or [])}
        for draft in self.provider.cheat_drafts(since):
            for block in TAG.findall(draft):
                for mid, m in list(want.items()):
                    got = clean(block, mid, lambda w, mid=mid: self.provider.knows(mid, w))
                    if got:
                        self._put(m, got)
                        del want[mid]
        if want and self.clock() - since < EXPIRES:
            return
        if want:  # no usable draft in time: count it, so a mod that never works ends at the button
            tired = store.read_lenient(self.tries, {})
            store.write_whole(self.tries, {**tired, **{self._key(m): tired.get(self._key(m), 0) + 1 for m in want.values()}})
        self.taken.unlink(missing_ok=True)

    def _offer(self):
        """Leave the note for the next session, or take it back when nothing is to be written any more."""
        todo = []
        if choice(self._folder) and not self.taken.exists():
            tired = store.read_lenient(self.tries, {})
            todo = [m for m in self.missing() if tired.get(self._key(m), 0) < TRIES][:BATCH]
        ids = [m["id"] for m in todo]
        if not ids:
            self.note.unlink(missing_ok=True)
            if not self.taken.exists():
                self.provider.cheat_prepare([])
            return
        if store.read_lenient(self.note, {}).get("mods") == ids:
            return
        self.note.unlink(missing_ok=True)
        if self.provider.cheat_prepare(ids):
            self.dir.mkdir(parents=True, exist_ok=True)
            store.write_whole(self.note, {"mods": ids, "text": self.provider.cheat_note(ids)})

    def start(self):
        """The button: one session now, for what is missing. {"mode": "opened" | "copy", "prompt", "reason"}."""
        with self.lock:
            ids = [m["id"] for m in self.missing()][:BATCH]
            if not ids:
                return {"mode": "nothing", "prompt": "", "reason": "Every mod is in your cheat sheet."}
            if not self.provider.cheat_prepare(ids):
                return {"mode": "failed", "prompt": "", "reason": "The /isaya-cheatsheet skill is not installed. Run: python isaya.py install"}
            self.note.unlink(missing_ok=True)
            self.dir.mkdir(parents=True, exist_ok=True)
            store.write_whole(self.taken, {"mods": ids})
            folder = self.sheet.path().parent
            folder.mkdir(parents=True, exist_ok=True)
            return self.provider.cheat_start(ids, folder)
