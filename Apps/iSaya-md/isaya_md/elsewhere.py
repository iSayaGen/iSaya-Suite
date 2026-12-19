r"""Markdown files outside every project and folder the app walks: the Tree's section "Other folders" (decision 0028).

  places(touched, folders, hist, listed)   [Place] for
    - the agent's own instruction files (isaya_core's adapter names them): "Agent setup"
    - files an agent wrote or changed (touched: the Terminal's event log). In a git repo the whole repo is a place; anywhere else only
      the file itself is listed, never its neighbours: nobody asked to open Documents

Never a place: hidden folders, AppData, temp folders, the vault, the apps' own data, and Claude's folder except the files named above.
Nothing is moved, made or written; a file that is gone is simply not listed.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

from isaya_core.ids import path_key as key
from isaya_core.places import home_dir

from .access import inside

SETUP = "Agent setup"
PASSED = {"appdata", "$recycle.bin", "program files", "program files (x86)", "windows"}


@dataclass
class Place:
    name: str
    root: str
    files: list = field(default_factory=list)  # the single files listed; empty: the whole root is walked (a repo)


def _setup(folders):
    try:
        from isaya_core.adapters.claude_code import setupfiles
        return setupfiles.files(folders.claude)
    except Exception:  # never in the way of the list
        return {}


def _repo(folder, known):
    """The git repo around a folder, or None. known: folder -> answer, for this one look."""
    todo, here, top = [], folder, None
    while here not in known:
        todo.append(here)
        if os.path.exists(os.path.join(here, ".git")):
            top = here
            break
        up = os.path.dirname(here)
        if up == here:
            break
        here = up
    else:
        top = known[here]
    known.update(dict.fromkeys(todo, top))
    return top


def _passed_over(path, skip_dirs):
    return any(p.startswith(".") or p.lower() in PASSED or p in skip_dirs for p in Path(path).parts[1:-1])


def places(touched, folders, hist, listed, skip_dirs):
    """listed(path key): is this file in a folder the app walks already?"""
    # compared as text, a folder as written and as it really is: looking every file up on disk would take a second at each refresh.
    # Where a listed file really lies is checked by the index and again by access.check.
    kept_out = [k for x in (hist, folders.claude, folders.claude_app, folders.data, folders.cache, *folders.temp_roots) if x
                for k in {key(os.path.normpath(x)), key(Path(x).resolve())}]
    home = key(home_dir())
    out, repos, single, known = [], {}, {}, {}
    wanted = dict.fromkeys(touched)
    mine = []
    for file, own in _setup(folders).items():
        mine.append(str(file)) if own else wanted.setdefault(str(file))
    if mine:
        out.append(Place(SETUP, str(folders.claude), mine))
    for path in wanted:
        path = os.path.normpath(path)
        if not os.path.isabs(path) or path.startswith("\\\\") or listed(key(path)) or _passed_over(path, skip_dirs):
            continue  # a network path is never asked for: Windows would contact that computer
        if any(inside(key(path), x) for x in kept_out) or not os.path.isfile(path):
            continue
        top = _repo(os.path.dirname(path), known)
        if top and len(Path(top).parts) > 2 and not inside(home, key(top)) and not any(inside(x, key(top)) for x in kept_out):
            repos.setdefault(key(top), top)
        else:
            single.setdefault(os.path.dirname(path), []).append(path)
    out += [Place(os.path.basename(r), r) for r in repos.values()]
    out += [Place(os.path.basename(d) or d, d, files) for d, files in single.items()]
    names = {}
    for p in out:
        names.setdefault(p.name.lower(), []).append(p)
    for same in names.values():
        if len(same) > 1:  # two folders of one name: the folder above tells them apart
            for p in same:
                p.name = f"{p.name} ({os.path.basename(os.path.dirname(p.root)) or p.root})"
    return out
