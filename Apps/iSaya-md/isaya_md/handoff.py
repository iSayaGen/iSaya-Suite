"""Hand to harness: which folder a session starts in, what the panel may offer, and starting it.

Sessions always start in a workspace, and the folder goes by where the file lives, not by its type:

- A file of a project: that project's workspace.
- Workbench: the cross-project workspace (setting `cross_project_workspace`; none unless set).
- Library: its `project:` property, else the cross-project workspace.

The page never sends a path. It says "auto", CREATE, or the name of a folder this module offered. When there is no such
workspace the panel says so and offers to make one or to pick a folder; a folder that does not exist is never opened.
"""
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import access
from isaya_core.adapters.claude_code import session
from .files import Answer
from .newfile import RESERVED, cross_name
from isaya_core.ids import path_key as key
from .settings import REPO

SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
CREATE = ":create"  # the panel's "make a new workspace". Windows allows no folder with this name, so it can never be one of the choices


@dataclass(frozen=True)
class Place:
    """Where a handed-over session would start: a folder, or why there is none yet and what the person can pick."""
    folder: Path | None  # None: no workspace yet, and the person has to say where
    why: str
    create: str | None = None  # the name CREATE would make
    choices: tuple = field(default=())  # names of folders the person may pick


def _usable_name(name):
    return bool(SAFE_NAME.fullmatch(name)) and name.split(".")[0].upper() not in RESERVED and not name.endswith(".")


def _real(path):
    return key(os.path.realpath(path))


def _clear_of_vault(place_keys, vault):
    return not any(access.inside(p, v) or access.inside(v, p) for p in place_keys for v in vault)


def _choices(app, snapshot):
    """The folders in the workspaces folder. A link or a junction counts by where it really goes: into the vault or out of the
    workspaces folder, it is not offered."""
    root = app.settings.workspaces_root
    if root is None or not root.is_dir():
        return ()
    try:
        names = sorted((e.name for e in os.scandir(root) if e.is_dir() and not e.name.startswith(".") and e.name != CREATE), key=str.lower)
        top, vault = _real(root), {*snapshot.vault_keys, *(_real(v) for v in snapshot.vault_keys)}
        real = {n: _real(root / n) for n in names}
    except OSError:
        return ()
    return tuple(n for n in names if real[n] != top and access.inside(real[n], top) and _clear_of_vault((key(root / n), real[n]), vault))


def _project_source(snapshot, name):
    projects = [s for s in snapshot.sources if s["source"] == "project" and not s.get("other")]
    return next((s for s in projects if s["name"] == name), None) or next((s for s in projects if s["name"].casefold() == name.casefold()), None)


def _workspace_of(app, source):
    settings = app.settings
    found = [Path(r) for r in source["roots"] if app.terminal.where(r, settings.workspaces_root) == "workspace" and Path(r).is_dir()]
    return min(found, key=lambda p: len(os.fspath(p)), default=None)


def _none(app, snapshot, why, name):
    root = app.settings.workspaces_root
    if root is None:
        return Place(None, f"{why} No workspaces folder is set: set \"workspaces_root\" in the shared settings (device.json).")
    choices = _choices(app, snapshot)
    # a name that is taken may only be taken by a folder that could be picked anyway: a junction out of the rule is not reused
    free = not os.path.lexists(root / name) or any(key(n) == key(name) for n in choices)
    create = name if root.is_dir() and _usable_name(name) and free else None
    return Place(None, why, create, choices)


def _project_place(app, snapshot, source, why_ok):
    folder = _workspace_of(app, source)
    if folder is not None:
        return Place(folder, why_ok)
    return _none(app, snapshot, f"{source['name']} has no workspace yet. Make one, or pick a folder.", f"{source['name']}-dev")


def _cross_place(app, snapshot, reason):
    """The cross-project workspace. `reason` is a sentence without its full stop, saying why a session belongs there."""
    name = cross_name(app.settings)
    if name is None:
        return _none(app, snapshot, f"{reason}. No cross-project workspace is set (\"cross_project_workspace\" in local.json): pick a folder.", "")
    root = app.settings.workspaces_root
    if root is not None and (root / name).is_dir():
        return Place(root / name, f"{reason}, so it goes to {name}.")
    return _none(app, snapshot, f"{reason}, so it goes to {name}. That workspace does not exist yet.", name)


def place(app, snapshot, row):
    """Where a session on this file starts."""
    name = row["name"]
    if row.get("section") == "other":
        return _cross_place(app, snapshot, f"{name} lies in {row['project']}, which belongs to no project")
    if row["source"] == "project":
        source = _project_source(snapshot, row["project"])
        if source is None:
            return _none(app, snapshot, f"{row['project']} has no workspace yet. Make one, or pick a folder.", f"{row['project']}-dev")
        why = f"{name} lives in {source['name']}'s workspace." if row["where"] == "workspace" else f"{name} lives in {source['name']}'s code folder. Sessions start in the project's workspace."
        return _project_place(app, snapshot, source, why)
    if row["source"] == "library":
        wanted = row.get("props", {}).get("project")
        if isinstance(wanted, str) and wanted.strip():
            source = _project_source(snapshot, wanted.strip())
            if source is not None:
                return _project_place(app, snapshot, source, f"This note says project: {wanted.strip()}, so the session starts in that project's workspace.")
            return _cross_place(app, snapshot, f"This note says project: {wanted.strip()}, and no project has that name")
        return _cross_place(app, snapshot, "This note names no project")
    if row["source"] == "code":
        return _cross_place(app, snapshot, f"{name} is in the Code folder ({row.get('repo') or 'no repo'}) and belongs to no registered project")
    return _cross_place(app, snapshot, f"{name} is in the Workbench and belongs to no single project")


def python_for_agents():
    """The interpreter an agent can run. pythonw shows no output, and an agent has to see whether its report worked."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        exe = exe.with_name("python.exe")
    return os.fspath(exe)


def pin_command():
    """The command an agent runs to report a pin back to this app."""
    return f'"{python_for_agents()}" "{REPO / "run.py"}" pin'


def _row(snapshot, file_id):
    row = next((f for f in snapshot.files if f["id"] == file_id), None)
    if row is None:
        raise Answer(404, "gone", "This file is not in the list any more.")
    return row


def _note(folder):
    if folder is None or (folder / "AGENTS.md").exists() or (folder / "CLAUDE.md").exists():
        return None
    return "This workspace has no AGENTS.md yet, so the session starts without its rules."


def offer(app, file_id):
    """What the panel shows for this file."""
    snapshot = app.index.current()
    where = place(app, snapshot, _row(snapshot, file_id))
    return {"folder": os.fspath(where.folder) if where.folder else None, "why": where.why, "note": _note(where.folder), "create": where.create,
            "choices": list(where.choices), "command": pin_command()}


def _target(app, snapshot, row, where):
    """(folder, whether it still has to be made) for this answer of the panel. Nothing is made here."""
    found = place(app, snapshot, row)
    if found.folder is not None:
        if where != "auto":
            raise Answer(400, "bad_place", "That place is not one this app offers.")
        return found.folder, False
    root = app.settings.workspaces_root
    if where == CREATE and found.create:
        return root / found.create, True
    if isinstance(where, str) and where in found.choices:
        return root / where, False
    raise Answer(422, "no_workspace", found.why)


def _make(folder):
    try:
        folder.mkdir(exist_ok=True)
    except OSError as e:
        raise Answer(500, "write_failed", f"The workspace could not be made ({e.__class__.__name__}).") from None


def _named(prompt, pin_ids):
    """The ticked pins whose id stands in the prompt as a word of its own. The person can edit the prompt, so this is what was really handed over."""
    return [i for i in pin_ids if re.search(rf"(?<![0-9A-Za-z]){re.escape(i)}(?![0-9A-Za-z])", prompt)]


def start(app, file_id, where, prompt, pin_ids, auto):
    """Marks the ticked pins the prompt names as sent, in one write, and hands the prompt to the harness. Every way this can end
    still has the prompt on its way to a session, so the pins are marked first. Anything that stops it stops it before a folder
    is made or anything has started: ticks of which the prompt names none, or a pin that went away."""
    snapshot = app.index.current()
    row = _row(snapshot, file_id)
    folder, to_make = _target(app, snapshot, row, where)
    named = _named(prompt, pin_ids)
    if pin_ids and not named:
        raise Answer(422, "none_named", "The prompt names none of the ticked comments, so nothing was started. Put a comment's id back in it, or untick them all.")
    file_key = key(row["path"])
    app.pins.require(file_key, named)
    if to_make:
        _make(folder)
    if named:
        app.pins.send(file_key, named, auto)
    return {**session.start_session(os.fspath(folder), prompt), "folder": os.fspath(folder)}


def open_folder(app, file_id, where):
    """For the fallback: the page copies the prompt first, because a window that opens takes the focus the clipboard needs."""
    snapshot = app.index.current()
    folder, to_make = _target(app, snapshot, _row(snapshot, file_id), where)
    if to_make:
        _make(folder)
    if not session.is_local(os.fspath(folder)):
        raise Answer(422, "not_local", "The session folder is not a local folder, so it was not opened.")
    try:
        os.startfile(os.fspath(folder))
    except (OSError, AttributeError) as e:
        raise Answer(500, "open_failed", f"The folder could not be opened ({e.__class__.__name__}): {folder}") from None
    return {"ok": True}
