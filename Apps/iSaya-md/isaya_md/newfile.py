"""+ New: where a new file may go, what it is made from, and making it.

The page never sends a path. It names a template, a title and a home key, and the keys are the ones this module offered
(offers()). The server builds the folder and the file name itself:

- Library and Workbench: the folder from local.json.
- Decision record: docs/decisions in a project's code folder, else in its workspace, next free number.
- Idea: no file. It goes to the Terminal's Later inbox, and the group is a project folder, the cross-project workspace (only when one is set), or none.

The file name is a slug of the title: ASCII letters and digits, at most SLUG_MAX characters, never empty, never a Windows
device name, never ending in a dot. The file is created with O_CREAT | O_EXCL, so an existing file is never touched: on a
clash a number is added. The folder of Library or Workbench is made only when the person says Create, and only when its parent
is there already.
"""
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from . import access
from .files import Answer
from isaya_core.ids import file_id, path_key as key

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"
SLUG_MAX = 60
TITLE_MAX = 200
PATH_MAX = 240  # Windows' classic limit is 260; leave room for the suffix of a clash
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
NUMBERED = re.compile(r"(\d{4})-")

# name, menu label, where it goes (words for the menu), which kind of home it needs
TEMPLATES = (
    ("idea", "Idea", "Later (dashboard)", "idea"),
    ("note", "Learning note", "Library", "library"),
    ("post", "Post draft", "Library", "library"),
    ("adr", "Decision record", None, "adr"),
    ("plan", "Plan", "Workbench", "workbench"),
)
KINDS = {name: kind for name, _, _, kind in TEMPLATES}


@dataclass(frozen=True)
class Home:
    """A folder a new file can be made in: its key, kind (library, workbench or adr), label and path."""
    key: str
    kind: str  # library, workbench or adr
    label: str
    folder: Path
    state: str  # ok, missing (set, will be made on Create), noparent, refused, unset
    line: str  # one sentence: exactly where the file will land
    project: str | None = None
    root: Path | None = None  # adr: the project folder the decisions live in


def clean_title(raw):
    """One line of text, no control characters, at most TITLE_MAX characters; "" when nothing is left."""
    if not isinstance(raw, str):
        return ""
    text = "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in raw)
    return " ".join(text.split())[:TITLE_MAX]


def slug(title, fallback="untitled", limit=SLUG_MAX):
    """A safe file stem from a title. Never empty, never a Windows device name, never ends in a dot or a dash."""
    ascii_text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:limit].rstrip("-") or fallback
    if text.split(".")[0].upper() in RESERVED:
        text = f"{text}-file"
    return text[:limit].rstrip("-") or fallback


def next_number(folder):
    """The next free NNNN for a decision record in this folder: one more than the highest, starting at 1."""
    highest = 0
    try:
        for name in os.listdir(folder):
            m = NUMBERED.match(name)
            if m:
                highest = max(highest, int(m.group(1)))
    except OSError:
        pass
    return f"{highest + 1:04d}"


def template_text(name):
    """The template's text with LF line endings, or None when there is no such file."""
    if name not in KINDS or KINDS[name] == "idea":
        return None
    try:
        return (TEMPLATE_DIR / f"{name}.md").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except OSError:
        return None


def render(text, title, number=""):
    """Fills the template in one pass, so a title that happens to contain {{date}} stays as it was typed."""
    values = {"title": title, "date": time.strftime("%Y-%m-%d"), "number": number}
    return re.sub(r"\{\{(title|date|number)\}\}", lambda m: values[m.group(1)], text)


# ---- where things can go

def cross_name(settings):
    """The name of the cross-project workspace (setting `cross_project_workspace`), or None when this PC has none."""
    name = settings.cross_project_workspace
    if not name or name.split(".")[0].upper() in RESERVED:
        return None
    return name


def _folder_state(folder, parent_ok=True):
    if folder.is_dir():
        return "ok"
    return "missing" if parent_ok and folder.parent.is_dir() else "noparent"


def _source(snapshot, name):
    return next((s for s in snapshot.sources if s["source"] == name), None)


def _simple_home(kind, label, folder, snapshot):
    """Library or Workbench. `folder` is None when local.json does not set it."""
    if folder is None:
        return Home(kind, kind, label, Path(), "unset", f"The {label} folder is not set. Set \"{kind}\" in local.json to use it.")
    source = _source(snapshot, kind)
    state = "refused" if source and source.get("refused") else _folder_state(folder)
    if state == "refused":
        line = f"The {label} folder is set, but this app is not allowed to use it."
    elif state == "missing":
        line = f"The {label} folder does not exist yet. Create makes it at {folder}, and the file goes in it."
    elif state == "noparent":
        line = f"The {label} folder does not exist, and neither does the folder around it ({folder.parent}), so nothing was made."
    else:
        line = f"Saved in {label}: {folder}"
    return Home(kind, kind, label, folder, state, line)


def _decision_homes(settings, terminal, snapshot):
    homes = []
    for source in snapshot.sources:
        if source["source"] != "project" or source.get("other"):
            continue
        roots = [Path(r) for r in source["roots"] if Path(r).is_dir()]
        placed = [(r, terminal.where(os.fspath(r), settings.workspaces_root)) for r in roots]
        code = [(r, w) for r, w in placed if w != "workspace"]
        chosen = code or placed
        for root, where in chosen:
            folder = root / "docs" / "decisions"
            label = source["name"] + (f" · {root.name}" if len(chosen) > 1 else "")
            nxt = next_number(folder)
            state = "ok" if folder.is_dir() else "missing"
            made = "" if state == "ok" else " It will be made."
            line = f"Saved in docs/decisions of {source['name']} ({where}): {folder}, as number {nxt}.{made}"
            homes.append(Home(f"adr-{file_id(root)}", "adr", label, folder, state, line, project=source["name"], root=root))
    return sorted(homes, key=lambda h: (h.label.lower(), h.key))


def homes(settings, terminal, snapshot):
    """Every home this app offers right now, by key."""
    out = {h.key: h for h in (_simple_home("library", "Library", settings.library, snapshot), _simple_home("workbench", "Workbench", settings.workbench, snapshot))}
    out.update({h.key: h for h in _decision_homes(settings, terminal, snapshot)})
    return out


def ideas(settings, snapshot):
    """The groups of the Later inbox, by key: a project's workspace (or its first folder), the cross-project workspace if one is set, none.
    `value` is what the Terminal's /note passes as the project: a folder, or "" for General."""
    out = []
    for source in sorted((s for s in snapshot.sources if s["source"] == "project" and not s.get("other")), key=lambda s: s["name"].lower()):
        roots = source["roots"]
        place = next((r for r in roots if settings.workspaces_root and access.inside(key(r), key(settings.workspaces_root))), roots[0] if roots else "")
        out.append({"key": f"idea-{file_id(source['name'])}", "label": source["name"], "project": source["name"], "value": os.fspath(place)})
    cross = cross_name(settings)
    if settings.workspaces_root and cross:
        out.append({"key": "cross", "label": f"{cross} (cross-project)", "project": None, "value": os.fspath(Path(settings.workspaces_root) / cross)})
    out.append({"key": "general", "label": "General (no project)", "project": None, "value": ""})
    return out


def offers(settings, terminal, snapshot):
    """What the page may ask for: the templates, the homes and the groups for an idea. Nothing in it is a secret, and every key
    in it is one the server will accept back."""
    found = homes(settings, terminal, snapshot)
    return {
        "templates": [{"name": n, "label": label, "to": to, "kind": kind} for n, label, to, kind in TEMPLATES],
        "homes": [{"key": h.key, "kind": h.kind, "label": h.label, "state": h.state, "line": h.line, "project": h.project} for h in found.values()],
        "ideas": [{"key": i["key"], "label": i["label"], "project": i["project"]} for i in ideas(settings, snapshot)],
        "terminal": terminal.found,
    }


# ---- making the file

def _name_space(folder, extra=0):
    """How many characters a file stem may have in this folder before the whole path gets too long."""
    return PATH_MAX - len(os.fspath(folder)) - 1 - len(".md") - 5 - extra


def _create(folder, stem, data):
    """Creates folder/stem.md (or stem-2.md ...) with these bytes. Never replaces a file. Returns the path."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for n in range(1, 100):
        path = folder / (f"{stem}.md" if n == 1 else f"{stem}-{n}.md")
        try:
            fd = os.open(path, flags, 0o666)
        except FileExistsError:
            continue
        except PermissionError:
            raise Answer(423, "locked", "This folder does not allow a new file right now.") from None
        except OSError as e:
            raise Answer(500, "write_failed", f"The file could not be created ({e.__class__.__name__}).") from None
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        except OSError as e:
            try:
                os.unlink(path)
            except OSError:
                pass
            raise Answer(500, "write_failed", f"The file could not be written ({e.__class__.__name__}).") from None
        return path
    raise Answer(409, "exists", "Too many files with this name are there already.")


def create(app, template, title, home_key):
    """Makes a new file from a template. Returns {id, listed, name}. Raises files.Answer; nothing is left behind on a refusal."""
    kind = KINDS.get(template) if isinstance(template, str) else None
    if kind is None or kind == "idea":
        raise Answer(400, "bad_request", "Unknown template.")
    title = clean_title(title)
    if not title:
        raise Answer(400, "bad_request", "A new file needs a title.")
    text = template_text(template)
    if text is None:
        raise Answer(500, "no_template", "The template file is missing.")
    snapshot = app.index.current()
    home = homes(app.settings, app.terminal, snapshot).get(home_key) if isinstance(home_key, str) else None
    if home is None or home.kind != kind:
        raise Answer(400, "bad_home", "That place is not one this app offers.")
    if home.state in ("unset", "refused", "noparent"):
        raise Answer(422, "unavailable", home.line)
    made = []  # every folder this call makes, deepest first, so a refusal can take them all away again
    if home.state == "missing":
        try:
            if home.kind == "adr":
                p = home.folder
                while not p.exists() and p != p.parent:
                    made.append(p)
                    p = p.parent
                home.folder.mkdir(parents=True, exist_ok=True)  # below a project folder that exists
            else:
                home.folder.mkdir()  # the folder around it exists (the state said so)
                made.append(home.folder)
        except FileExistsError:
            made = []
        except OSError as e:
            raise Answer(500, "write_failed", f"The folder could not be made ({e.__class__.__name__}).") from None
        snapshot = app.index.refresh_now()
    folder = home.folder.resolve()
    number = next_number(folder) if kind == "adr" else ""
    room = _name_space(folder, len(number) + 1 if number else 0)
    if room < 8:
        raise Answer(400, "too_long", "The folder's path is too long for a new file.")
    stem = slug(title, fallback=template, limit=min(SLUG_MAX, room))
    stem = f"{number}-{stem}" if number else stem
    target = folder / f"{stem}.md"
    if key(os.path.dirname(os.path.realpath(target))) != key(folder) or not access.safe_place(Path(os.path.realpath(target)), snapshot, access.MD):
        if made:
            for d in made:  # deepest first; only folders that are still empty
                try:
                    d.rmdir()
                except OSError:
                    break
            app.index.refresh_now()
        raise Answer(422, "unavailable", "This place is not one the app may list files from.")
    path = _create(folder, stem, render(text, title, number).encode("utf-8"))
    snapshot = app.index.refresh_now()
    row = snapshot.by_key.get(key(path))
    return {"id": row["id"] if row else file_id(path), "listed": row is not None, "name": path.name}
