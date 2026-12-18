"""The bridge to iSaya Terminal: where it is, its folders, the vault and its projects, and the Later inbox.

Everything shared comes from isaya-core (`isaya_core.walk`, `places`, `vault`, `design`, `notes`), never from the Terminal's code: the
walk rules, the Terminal's folders (events.jsonl, design.json), the vault setting and check, projects.json and the Later inbox. This
module reads the Terminal's folder only to find out whether it is there (launch.py) and to start it (the command it builds).

load(folder, core) never raises: without the Terminal the app still lists Workbench and Library, and `reason` and Vault.reason say why.
Without the core (quiet start) nothing can be listed, and `reason` says so.

Read only, with two exceptions, both in the Later inbox: later_add() parks an idea, and later_set() ticks a note done or puts it back.
later_open() only reads. They go through isaya_core.notes (the shared data folder), so they need the core but not the Terminal.
projects.json is only read, never registered into or written.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

NEEDED = ("launch.py",)  # what makes a folder the Terminal
NOT_INSTALLED = "Projects come from iSaya Terminal, which is not installed."
TELL = "Set $ISAYA_TERMINAL or \"apps\" in isaya-core's device.json to its folder."


@dataclass(frozen=True)
class Vault:
    """The Terminal vault's state (on, off, refused, missing, unreadable, unknown) and its project rows."""
    state: str  # on, off, refused, missing, unreadable or unknown (no Terminal, or no core)
    hist: Path | None = None  # the configured vault: never listed, even when it is refused
    reason: str = ""
    rows: list = field(default_factory=list)  # project rows with "name" and "paths"


class Terminal:
    """Read-only link to iSaya Terminal's folder: vault, projects and design. Never writes there."""
    def __init__(self, folder, core):
        self.folder = Path(folder) if folder is not None else None  # None: the core found no Terminal folder
        self.core = core  # the isaya_core module (the app never runs without it)
        self.found = False  # the Terminal's folder is there
        self.reason = ""
        self.later_reason = ""  # why the Later notes were not reachable at the last read ("" when they were)

    def folders(self):
        """The Terminal's folders as the core works them out (data, cache, app, Claude's folders, temp roots). Needs the core."""
        return self.core.places.terminal_folders(app=self.folder)

    def where(self, root, workspaces_root):
        """"workspace", "repo" or "folder" for a walked root (isaya_core.labels.where). Needs the core."""
        return self.core.labels.where(root, workspaces_root)

    def events_log(self):
        """Where the Terminal appends its event log (events.jsonl, format in its docs/events.md), or None without a Terminal.
        Only the path: nothing is read or made here."""
        if not self.found:
            return None
        data = self.folders().data
        return data / "events.jsonl" if data else None

    def _later_notes(self):
        """(isaya_core.notes, "") or (None, why). Needs only the core: the Later inbox lives in the shared data folder, so it works
        without the Terminal too. Never raises."""
        try:
            import isaya_core.notes as notes
            return notes, ""
        except Exception as e:
            return None, f"The Later notes could not be loaded ({e.__class__.__name__})."

    def later_add(self, text, project=""):
        """Parks an idea in the Later inbox (isaya_core.notes.later_add, the same call as /note).
        Returns "" on success, else a sentence saying why not. Never raises."""
        notes, why = self._later_notes()
        if notes is None:
            return why
        try:
            item = notes.later_add(text, project)
            if not item:
                return "The idea was empty, so nothing was parked."
            if not any(i.get("id") == item["id"] for i in notes.later_list()):  # checked again: the note must be in the file
                return "The Later inbox could not be written just now. Try again."
            return ""
        except notes.StoreError as e:  # its text is meant for the person (e.g. not migrated yet: run migrate)
            return str(e)
        except Exception as e:
            return f"The idea could not be parked ({e.__class__.__name__})."

    def _later_all(self):
        """Every well-formed note of the Later inbox as read now, or None when the Later notes are not reachable
        (`later_reason` then says why)."""
        notes, why = self._later_notes()
        if notes is None:
            self.later_reason = why
            return None
        try:
            items = notes.later_list()
        except notes.StoreError as e:  # its text is meant for the person (e.g. notes in two places: run migrate)
            self.later_reason = str(e)
            return None
        except Exception as e:
            self.later_reason = f"The Later notes could not be read ({e.__class__.__name__})."
            return None
        if not isinstance(items, list):
            return None
        self.later_reason = ""
        return [i for i in items if isinstance(i, dict) and isinstance(i.get("id"), str) and isinstance(i.get("text"), str)]

    def later_open(self):
        """The notes of the Later inbox that are not done, or None when the Later notes are not reachable. Only reads. Never raises."""
        items = self._later_all()
        return None if items is None else [i for i in items if not i.get("done")]

    def later_stamp(self):
        """A text that changes when the Later inbox file changes, or None when there is no such file. It only asks for the file's facts:
        unlike a read, that cannot get in the way of a save. Never raises."""
        notes, _ = self._later_notes()
        if notes is None:
            return None
        try:
            found = os.stat(notes.later_path())
        except Exception:
            return None
        return f"{found.st_mtime_ns}-{found.st_size}"

    def later_has(self, item_id):
        """True when the inbox holds a note with this id (done or not), False when it does not, None when the notes are not reachable."""
        items = self._later_all()
        return None if items is None else any(i["id"] == item_id for i in items)

    def later_set(self, item_id, done):
        """Ticks a note of the Later inbox done, or puts it back (isaya_core.notes.later_change "done" or "undo"). Returns "" on success,
        else a sentence saying why not. Never raises."""
        notes, why = self._later_notes()
        if notes is None:
            return f"{why} The note was not changed."
        try:
            notes.later_change(item_id, "done" if done else "undo")
            mine = next((i for i in notes.later_list() if i.get("id") == item_id), None)
            if mine is None or bool(mine.get("done")) != done:  # checked again: the change must be in the file
                return "The Later inbox could not be written just now. Try again."
            return ""
        except notes.StoreError as e:  # its text is meant for the person (e.g. not migrated yet: run migrate)
            return str(e)
        except Exception as e:
            return f"The note could not be changed ({e.__class__.__name__})."

    def vault(self):
        """The vault's state and its project rows. Workbench and Library do not depend on this. Never raises."""
        if not self.found:
            hist = None  # the vault and the Terminal's data folder stay refused without the Terminal: only its app folder is missing
            try:
                hist = self.core.vault.vault_setting(os.environ, self.folders().data)
            except Exception:
                pass
            return Vault("unknown", hist, NOT_INSTALLED)
        hist = None
        try:
            folders = self.folders()
            hist = self.core.vault.vault_setting(os.environ, folders.data)
            return self._vault(hist, folders)
        except Exception as e:  # keep hist: a configured vault is never listed, whatever went wrong
            return Vault("unreadable", hist, f"The vault could not be read ({e.__class__.__name__}: {e})."[:300])

    def _vault(self, hist, folders):
        vault = self.core.vault
        if hist is None:
            return Vault("off", reason="Vault off: " + vault.VAULT_UNSET + ". Projects stay empty; Workbench and Library still work.")
        why = vault.check_vault(hist, folders.app, folders.claude, folders.claude_app)
        if why:
            return Vault("refused", hist, f"Vault off: {why}. Projects stay empty; Workbench and Library still work.")
        if not hist.is_dir():
            return Vault("missing", hist, f"The vault folder does not exist yet ({hist}). Projects stay empty; Workbench and Library still work.")
        data, why = vault.read_projects(hist)
        if data is None:
            return Vault("unreadable", hist, f"{why}. Projects stay empty; Workbench and Library still work.")
        return Vault("on", hist, rows=list(data["projects"].values()))


def load(folder, core):
    """A Terminal for this folder; found is False when it is not there. `core` is the loaded isaya_core module. Never raises."""
    t = Terminal(folder, core)
    if folder is None:
        t.reason = f"iSaya Terminal was not found. {TELL}"
    else:
        try:
            missing = [n for n in NEEDED if not (Path(folder) / n).is_file()]
            if missing:
                t.reason = f"iSaya Terminal not found in {folder} (no {' or '.join(missing)}). {TELL}"
            else:
                t.found = True
        except Exception as e:
            t.reason = f"iSaya Terminal in {folder} could not be checked ({e.__class__.__name__}: {e}). {TELL}"[:400]
    return t
