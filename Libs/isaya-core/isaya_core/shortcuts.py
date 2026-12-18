r"""The apps' shortcuts in the Start menu and on the desktop (decision 0004, ecosystem decision 0016).

A shortcut runs an app's launcher with the windowless Python and carries the app ID of the app's window (windowid.APP_IDS), so a
pinned shortcut and the window are one taskbar button. **Ours** means: the shortcut carries one of these app IDs. Only those are
ever changed or removed; another shortcut with the same name is left alone and reported.

  specs(repo, python)            what the three apps' shortcuts should say, for this clone of the repo
  places()                       the real folders: {"start", "desktop", "taskbar"}
  plan(specs, folders, desktop)  [Change]: what is missing, what has to be repaired, what is in the way. Reads only
  apply(changes)                 does it
  plan_removal(folders)          [Change]: ours in the Start menu and on the desktop, and pins that only a person can take away
  lasting_python()               a Python that is still there next month: never one of a virtual environment

A repair keeps the file where it is and under the name it has, so a shortcut someone renamed or moved into a subfolder stays there
and never gets a twin. A taskbar pin is a shortcut file too: ours are repaired, never made and never deleted (Windows would keep a
dead button).

Windows calls through ctypes (IShellLink, IPropertyStore); nothing is run. Tests give their own folders: places() refuses under
pytest. Standard library only.
"""
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import windowid

FLAG = "--shortcut"  # tells a launcher that nobody sees its console: errors go into a small window
APPS = (  # folder in Apps\, shown name, script, what it is
    ("iSaya-Terminal", "iSaya Terminal", "launch.py", "Live dashboard for AI coding agents"),
    ("iSaya-md", "iSaya md", "run.py", "Read and edit your Markdown files"),
    ("iSaya-db", "iSaya db", "run.py", "Look into SQLite databases, read only"),
)
ICON = "icon.ico"  # in the app's folder, made from its icon.svg (tools\make_icons.py)

_CLSID_LINK = (0x00021401, 0x0000, 0x0000, bytes.fromhex("C000000000000046"))
_IID_LINK = (0x000214F9, 0x0000, 0x0000, bytes.fromhex("C000000000000046"))
_IID_FILE = (0x0000010B, 0x0000, 0x0000, bytes.fromhex("C000000000000046"))
_FOLDERS = {"desktop": (0xB4BFCC3A, 0xDB2C, 0x424C, bytes.fromhex("B0297FE99A87C641")),
            "start": (0xA77F5D77, 0x2E2B, 0x44C3, bytes.fromhex("A6A2ABA601054A51")),
            "roaming": (0x3EB685DB, 0x65F9, 0x4CF6, bytes.fromhex("A03AE3EF65729F3D"))}
TASKBAR = r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar"
WHERE = {"start": "Start menu", "desktop": "desktop", "taskbar": "taskbar"}


class ShortcutError(Exception):
    """A shortcut could not be read or written; the text says which."""


@dataclass(frozen=True)
class Link:
    """What a shortcut file says."""
    target: str = ""
    arguments: str = ""
    folder: str = ""  # where the program starts
    icon: str = ""
    app_id: str = ""
    description: str = ""

    def same(self, other):
        """True when both do the same thing (paths compare as Windows does)."""
        def fold(link):
            return (os.path.normcase(link.target), os.path.normcase(link.arguments), os.path.normcase(link.folder),
                    os.path.normcase(link.icon), link.app_id, link.description)
        return fold(self) == fold(other)


@dataclass(frozen=True)
class Change:
    """One thing to do or to say. `action`: make, repair, same, foreign (not ours: left alone), remove, unpin (by hand)."""
    action: str
    where: str  # start, desktop or taskbar
    path: Path
    link: Link | None = None

    @property
    def text(self):
        name, where = self.path.stem, WHERE[self.where]
        return {"make": f'add "{name}" to the {where}', "repair": f'repair "{name}" ({where})',
                "same": f'"{name}" is fine ({where})', "remove": f'remove "{name}" ({where})',
                "foreign": f'"{name}" ({where}) is another program\'s shortcut: left alone ({self.path})',
                "unpin": f'"{name}" is pinned to the taskbar: right-click it there and choose Unpin'}[self.action]


# ---------- one shortcut file ----------
def _com():
    api = windowid._api()
    if api is None:
        raise ShortcutError("Shortcuts need Windows.")
    ct = api["ctypes"]
    api["ole32"].CoCreateInstance.argtypes = [ct.POINTER(api["GUID"]), ct.c_void_p, ct.c_uint32, ct.POINTER(api["GUID"]),
                                              ct.POINTER(ct.c_void_p)]
    api["ole32"].CoCreateInstance.restype = ct.c_long
    return api


class _Open:
    """The COM objects of one shortcut: its link, its file and its properties. Released at the end."""

    def __init__(self):
        self.api = _com()
        self.ct, self.objects = self.api["ctypes"], []

    def __enter__(self):
        try:
            self.link = self._made()
            self.file = self._side(_IID_FILE)
            self.properties = self._side(windowid._IID_PROPERTY_STORE)
        except ShortcutError:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        for store in reversed(self.objects):
            windowid._call(self.ct, store, 2, self.ct.c_ulong)  # Release

    def _keep(self, store, result):
        if result != 0 or not store.value:
            raise ShortcutError("Windows gave no shortcut object.")
        self.objects.append(store)
        return store

    def _made(self):
        store, guid = self.ct.c_void_p(), self.api["guid"]
        return self._keep(store, self.api["ole32"].CoCreateInstance(
            self.ct.byref(guid(_CLSID_LINK)), None, 1, self.ct.byref(guid(_IID_LINK)), self.ct.byref(store)))

    def _side(self, iid):
        store, g = self.ct.c_void_p(), self.api["guid"](iid)
        return self._keep(store, self.call(self.link, 0, (self.ct.c_void_p, self.ct.byref(g)), (self.ct.c_void_p, self.ct.byref(store))))

    def call(self, store, index, *args):
        return windowid._call(self.ct, store, index, self.ct.c_long, *args)

    def text(self, index, *more):
        buffer = self.ct.create_unicode_buffer(2048)
        self.call(self.link, index, (self.ct.c_wchar_p, buffer), (self.ct.c_int, 2048), *more)
        return buffer.value

    def need(self, result, what):
        if result < 0:
            raise ShortcutError(f"Windows refused to {what} (0x{result & 0xFFFFFFFF:08X}).")


def read(path):
    """The Link in a shortcut file. Raises ShortcutError when it cannot be read."""
    with _Open() as o:
        ct = o.ct
        o.need(o.call(o.file, 5, (ct.c_wchar_p, str(path)), (ct.c_uint32, 0)), f"read {path}")  # Load, read only
        target = o.text(3, (ct.c_void_p, None), (ct.c_uint32, 4))  # GetPath, as written
        number = ct.c_int()
        icon = o.text(16, (ct.c_void_p, ct.byref(number)))
        key, value = o.api["KEY"](o.api["guid"](windowid._FMTID), 5), o.api["PV"]()
        app_id = ""
        if o.call(o.properties, 5, (ct.c_void_p, ct.byref(key)), (ct.c_void_p, ct.byref(value))) == 0:
            if value.vt == windowid._VT_LPWSTR and value.value:
                app_id = ct.wstring_at(value.value)
            o.api["ole32"].PropVariantClear(ct.byref(value))
        return Link(target, o.text(10), o.text(8), icon, app_id, o.text(6))


def write(path, link):
    """Writes a shortcut whole: made in a temp folder first, then put in place. Raises ShortcutError."""
    path = Path(path)
    with tempfile.TemporaryDirectory(prefix="isaya-shortcut-") as tmp:
        made = Path(tmp) / "new.lnk"
        with _Open() as o:
            ct = o.ct
            for index, value in ((20, link.target), (11, link.arguments), (9, link.folder), (7, link.description)):
                o.need(o.call(o.link, index, (ct.c_wchar_p, value)), f"make {path.name}")
            o.need(o.call(o.link, 17, (ct.c_wchar_p, link.icon), (ct.c_int, 0)), f"set the icon of {path.name}")
            key, text, value = o.api["KEY"](o.api["guid"](windowid._FMTID), 5), ct.c_void_p(), o.api["PV"]()
            o.need(o.api["shlwapi"].SHStrDupW(link.app_id, ct.byref(text)), f"make {path.name}")
            value.vt, value.value = windowid._VT_LPWSTR, text.value
            done = o.call(o.properties, 6, (ct.c_void_p, ct.byref(key)), (ct.c_void_p, ct.byref(value)))
            o.api["ole32"].PropVariantClear(ct.byref(value))
            o.need(done, f"set the identity of {path.name}")
            o.need(o.call(o.properties, 7), f"set the identity of {path.name}")  # Commit
            o.need(o.call(o.file, 6, (ct.c_wchar_p, str(made)), (ct.c_int, 1)), f"save {path.name}")  # Save
        part = path.with_name(path.name + ".isaya-tmp")
        try:
            part.write_bytes(made.read_bytes())
            os.replace(part, path)
        except OSError as e:
            raise ShortcutError(f"{path} could not be written ({e.strerror or e}).") from None
        finally:
            part.unlink(missing_ok=True)


# ---------- what it should say, and where ----------
def lasting_python():
    """(python.exe, "") outside any virtual environment: this one, or the base of the environment it runs in. (None, why) when
    there is none. Kept as given, never resolved: a link that always leads to the newest patch version stays a link."""
    if sys.prefix == sys.base_prefix:
        return Path(sys.executable), ""
    base = getattr(sys, "_base_executable", None)
    if base and Path(base).is_file() and os.path.normcase(base) != os.path.normcase(sys.executable):
        return Path(base), ""
    return None, f"this Python runs in a virtual environment ({sys.prefix}) whose base Python was not found"


def windowless(python):
    """pythonw.exe beside this python.exe, else the same file (a console window then shows)."""
    quiet = Path(python).with_name("pythonw.exe")
    return quiet if quiet.is_file() else Path(python)


def specs(repo, python):
    """{name: Link} of the three apps in this clone of the repo, run by this Python. An app whose folder is missing is left out."""
    out = {}
    for folder, name, script, about in APPS:
        app = Path(repo) / "Apps" / folder
        if (app / script).is_file():
            out[name] = Link(str(windowless(python)), f'"{app / script}" {FLAG}', str(app), str(app / ICON),
                             windowid.APP_IDS[folder], about)
    return out


def places():
    """The real folders, as Windows knows them (a desktop that OneDrive moved included)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("shortcuts.places() names the real Start menu and desktop: give the test its own folders")
    api = _com()
    ct, shell32, ole32 = api["ctypes"], api["shell32"], api["ole32"]
    shell32.SHGetKnownFolderPath.argtypes = [ct.POINTER(api["GUID"]), ct.c_uint32, ct.c_void_p, ct.POINTER(ct.c_void_p)]
    shell32.SHGetKnownFolderPath.restype = ct.c_long
    ole32.CoTaskMemFree.argtypes = [ct.c_void_p]
    found = {}
    for name, parts in _FOLDERS.items():
        text = ct.c_void_p()
        if shell32.SHGetKnownFolderPath(ct.byref(api["guid"](parts)), 0, None, ct.byref(text)) == 0:
            found[name] = Path(ct.wstring_at(text.value))
        ole32.CoTaskMemFree(text)
    roaming = found.pop("roaming", None)
    if roaming is not None:
        found["taskbar"] = roaming / TASKBAR
    return found


def ours(folder):
    """{path: Link} of every shortcut below `folder` that carries one of the apps' IDs. Unreadable ones are not ours."""
    out = {}
    for f in sorted(Path(folder).rglob("*.lnk")) if folder and Path(folder).is_dir() else []:
        try:
            link = read(f)
        except (ShortcutError, OSError):
            continue
        if link.app_id in windowid.APP_IDS.values():
            out[f] = link
    return out


def plan(wanted, folders, desktop=False):
    """What has to change: ours are repaired wherever they are; a missing one is made in the Start menu, and on the desktop when
    `desktop` is True. `wanted`: specs()."""
    by_id, changes = {link.app_id: link for link in wanted.values()}, []
    for where in ("start", "desktop", "taskbar"):
        folder = folders.get(where)
        if folder is None:
            continue
        have = ours(folder)
        for path, link in have.items():
            new = by_id.get(link.app_id)
            if new is not None:
                changes.append(Change("same" if link.same(new) else "repair", where, path, new))
        if where == "taskbar" or where == "desktop" and not desktop:
            continue
        for name, new in wanted.items():
            if any(link.app_id == new.app_id for link in have.values()):
                continue
            path = Path(folder) / f"{name}.lnk"
            changes.append(Change("foreign" if path.exists() else "make", where, path, new))
    return changes


def plan_removal(folders):
    """Every shortcut of ours: those in the Start menu and on the desktop go; a pin is only named."""
    return [Change("unpin" if where == "taskbar" else "remove", where, path, link)
            for where in ("start", "desktop", "taskbar") for path, link in ours(folders.get(where)).items()]


def apply(changes):
    """Does the changes that are work (make, repair, remove); gives back those. Raises ShortcutError at the first that fails. A file
    is looked at again right before it is touched, so one that is not ours any more stays."""
    done = []
    for c in changes:
        if c.action == "make":
            if c.path.exists():
                raise ShortcutError(f"{c.path} is there now and is not ours: nothing was changed there.")
            c.path.parent.mkdir(parents=True, exist_ok=True)
        elif c.action in ("repair", "remove"):
            if read(c.path).app_id != c.link.app_id:
                raise ShortcutError(f"{c.path} is not ours any more: nothing was changed there.")
        else:
            continue
        if c.action == "remove":
            c.path.unlink()
        else:
            write(c.path, c.link)
        done.append(c)
    if done:
        refresh()
    return done


def refresh():
    """Tells Explorer to draw changed icons now."""
    try:
        windowid._api()["shell32"].SHChangeNotify(0x08000000, 0, None, None)
    except (TypeError, AttributeError, OSError):
        pass

