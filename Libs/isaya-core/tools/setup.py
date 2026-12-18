r"""Set up iSaya on this device (decisions 0006, 0011, 0012):
    python Libs\isaya-core\tools\setup.py [--dry-run] [--yes] [--home PATH] [--code PATH] [--name TEXT] [--vault PATH]
                                          [--desktop | --no-desktop] [--plugins-from FOLDER] [--no-plugins]
    python Libs\isaya-core\tools\setup.py --remove-shortcuts [--dry-run] [--yes]

Run it from a clone of the iSaya-Suite repo (Apps\ and Libs\ side by side; the person clones the repo first). In order:
  1. checks: Python 3.11+ on Windows; Git; Claude Code; Chrome (the apps open their window in it);
  2. the private iSaya folder (`home`, never under OneDrive or Documents, never inside a git repo) and the data folder
     inside it (`<home>\Data`): asked once (--home answers it) and written to isaya-core's device.json; the data
     folder gets its marker (places.mark_data_folder). The Code folder (`code_root`, the folder that holds the
     repos): --code, else the folder above the iSaya-Suite repo, shown in the plan (unset when that is the user folder or a
     drive root). A folder already set in device.json is kept. Then your name for the apps ("Nova Terminal" instead of "iSaya
     Terminal", isaya_core.displayname, decision 0005): asked once at a terminal, Enter keeps iSaya; --name answers or changes
     it. Without an answer iSaya Terminal asks when it first opens;
  3. runs each app's own install (only the Terminal has one: isaya.py install; it makes its data folders, adds its
     hooks and /note to Claude Code and asks about the vault; --vault PATH answers that up front);
  4. adds iSaya Terminal, iSaya md and iSaya db to the Start menu, and to the desktop when you say so (asked; --desktop and
     --no-desktop answer it). Shortcuts of ours that point at an old place are repaired, also a pin on the taskbar; another
     program's shortcut is never touched (isaya_core.shortcuts, decision 0004). --remove-shortcuts takes ours away again and
     does nothing else;
  5. adds the marketplace isaya-plugins (from GitHub, iSayaGen/iSaya-Plugins; --plugins-from FOLDER uses a local clone
     instead, for development) and installs its plugins (only what is missing).

It shows the whole plan first and asks once ("Go ahead?"). --yes answers that; without a terminal and without --yes
it only shows the plan (exit code 3). --dry-run shows the plan and the Terminal's own dry run, and writes nothing.
Safe to run again: every step checks first and does only what is missing. It clones nothing.

It never deletes or overwrites anything but its own shortcuts: device.json gets only the keys that are missing, the data
folder only its marker and your name for the apps. ~\.claude changes only through the apps' own install commands and `claude plugin`. Exit codes: 0 done,
1 a check or step failed, 2 wrong arguments, 3 only the plan was shown.
"""
import sys

# First, and this file uses no newer syntax, so an older Python can still say why it stops.
MIN_PYTHON = (3, 11)

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parent.parent  # <repo>\Libs\isaya-core, the same rule as places.CORE_DIR
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))  # setup lives in the core it uses

MARKET = "isaya-plugins"  # the marketplace name (decision 0010: fixed for good)
GITHUB = "iSayaGen/iSaya-Plugins"  # where the marketplace is published
PLUGINS = ("isaya-ember", "isaya-progress", "isaya-appbuilder")  # what it holds (a local clone's own list wins)
APPS = ("iSaya-Terminal", "iSaya-md", "iSaya-db")
INSTALLS = {"iSaya-Terminal": ("isaya.py", "install")}  # an app's own install command; the other apps need none
BROWSERS = (("Chrome", r"Google\Chrome\Application\chrome.exe", "chrome"),)  # Chrome only (decision 0006, amended 2026-12-09)
PLUGIN_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)  # a marketplace or plugin name from a file
PLACES = ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA")  # as the apps' launchers look
SHELL_FOLDERS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
W = 14  # label width


def runtime_problem(version=None, platform=None):
    """Why this Python cannot run setup, or None."""
    version = sys.version_info if version is None else version
    platform = sys.platform if platform is None else platform
    if tuple(version[:2]) < MIN_PYTHON:
        return "iSaya needs Python %d.%d or newer; this is %d.%d. Install a newer Python and run setup with it." % (
            MIN_PYTHON + tuple(version[:2]))
    if platform != "win32":
        return "iSaya runs on Windows 10 or 11 only for now."
    return None


# ---------- the device: every part is replaced in the tests ----------
def run_command(cmd, cwd=None, capture=True, timeout=None, extra_env=None):
    """Runs one command: (exit code, stdout, stderr). Without capture it shares this terminal (questions work)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("setup.py runs no real command under pytest: give the test its own runner")
    env = dict(os.environ, **(extra_env or {}))
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=capture, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return 124, "", f"no answer within {timeout} s"
    except OSError as e:
        return 127, "", str(e.strerror or e)
    return p.returncode, p.stdout or "", p.stderr or ""


def ev(env, name):
    """env[name] whatever the case of the key (a copy of os.environ on Windows has only upper-case keys); None if unset."""
    if name in env:
        return env[name] or None
    up = name.upper()
    return next((v for k, v in env.items() if k.upper() == up), None) or None


def expand(text, env):
    """%NAME% replaced from env (the registry keeps Documents as %USERPROFILE%\\Documents)."""
    return re.sub(r"%([^%]+)%", lambda m: ev(env, m.group(1)) or m.group(0), text)


def documents_folders(env):
    """%USERPROFILE%\\Documents and the place Windows really keeps Documents (it may be moved, e.g. to OneDrive)."""
    found = [Path(ev(env, "USERPROFILE")) / "Documents"] if ev(env, "USERPROFILE") else []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SHELL_FOLDERS) as k:
            value = winreg.QueryValueEx(k, "Personal")[0]
        if value:
            found.append(Path(expand(value, env)))
    except (ImportError, OSError):
        pass
    return found


def stdin_is_terminal():
    """True when a person can answer a question at this console."""
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def real_device_file():
    """isaya-core's device.json on this device (places.core_home())."""
    from isaya_core import places
    return places.core_home() / places.DEVICE_FILE


class Device:
    """What setup reads from this device and how it acts. The tests give their own parts."""

    def __init__(self, env=None, run=None, which=None, tty=None, ask=None, documents=None, out=None,
                 python=None, venv=None, device_file=None, shortcut_folders=None, lasting=None):
        self.env = dict(os.environ) if env is None else env
        self.run = run or run_command
        self.which = which or shutil.which
        self.tty = stdin_is_terminal() if tty is None else tty
        self.ask = ask or input
        self.documents = documents or documents_folders
        self.out = out or (lambda line: print(line, flush=True))  # before an app's own output, not after
        self.python = python or sys.executable
        self.venv = (sys.prefix != sys.base_prefix) if venv is None else venv
        self._device_file = device_file
        self._shortcut_folders, self._lasting = shortcut_folders, lasting

    def shortcut_folders(self):
        """{"start", "desktop", "taskbar"}: the real folders, as Windows knows them."""
        from isaya_core import shortcuts
        return (self._shortcut_folders or shortcuts.places)()

    def lasting_python(self):
        """(python, why not) for the shortcuts: never one of a virtual environment."""
        from isaya_core import shortcuts
        return (self._lasting or shortcuts.lasting_python)()

    @property
    def device_file(self):
        if self._device_file is None:
            self._device_file = real_device_file()
        return self._device_file

    def say(self, label, text=""):
        self.out(f"{label:<{W}} {text}".rstrip())


# ---------- checks ----------
def key(p):
    """A path in the form used to compare real folders: the core's own rule (places._key: resolved, case folded)."""
    from isaya_core import places
    return places._key(p)


def inside(p, top):
    """True when `p` is `top` or lies inside it (places.is_inside: resolved, case folded)."""
    from isaya_core import places
    return places.is_inside(p, top)


def find_repo(core_dir):
    """The iSaya-Suite repo: the parent of Libs when the core sits in <repo>\\Libs and <repo>\\Apps is there too, else None."""
    libs = Path(core_dir).parent
    repo = libs.parent
    return repo if libs.name.lower() == "libs" and (repo / "Apps").is_dir() else None


def place_problems(folder, env, documents):
    """(refusals, warnings) for the private folder's place (decision 0006 point 1, 0011)."""
    from isaya_core import places
    refused, warned = [], []
    under = [ev(env, v) for v in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
             if ev(env, v) and inside(folder, ev(env, v))]
    if under:
        refused.append(f"it is under OneDrive ({under[0]})")
    elif any(part.lower().startswith("onedrive") for part in Path(folder).parts):
        refused.append("it is under OneDrive")
    for d in documents:
        if inside(folder, d):
            refused.append(f"it is under Documents ({d})")
            break
    repo = places.git_tree(folder)
    if repo is not None:
        refused.append(f"it is inside the git repo {repo} (data never lives in a repo)")
    home = ev(env, "USERPROFILE")
    if home and key(Path(folder).parent) != key(home):
        warned.append(f"decision 0006 suggests a folder right inside {home}, such as {Path(home) / 'iSaya'}")
    return refused, warned


def hook_python_problem(dev):
    """Why the Python running setup should not become the Terminal's hook Python, or None."""
    if dev.venv:
        return "it is a virtual environment (it may be deleted or rebuilt)"
    if inside(dev.python, tempfile.gettempdir()):
        return "it lives in a temp folder"
    return None


def browsers(env, which=None):
    """{name: path or None}, looked for where the apps' launchers look: the install folders, then the PATH (`which`)."""
    found = {}
    for name, rel, exe in BROWSERS:
        found[name] = next((Path(ev(env, v)) / rel for v in PLACES if ev(env, v) and (Path(ev(env, v)) / rel).is_file()),
                           None)
        on_path = which(exe) if found[name] is None and which else None
        if on_path and Path(on_path).is_file():
            found[name] = Path(on_path)
    return found


def version_of(dev, exe, args=("--version",)):
    """First line of `exe --version`, or None when it fails."""
    code, out, err = dev.run([exe, *args], capture=True, timeout=60)
    text = (out or err).strip().splitlines()
    return text[0] if code == 0 and text else None


# ---------- device.json: the private folder and the data folder ----------
def read_device(dev):
    """device.json as a dict ({} when missing), read by the core's one reader. Raises ValueError when it cannot be
    trusted (it is never rewritten then)."""
    from isaya_core import places
    try:
        return places._device_settings(dev.device_file)
    except places.PlacesError as e:
        raise ValueError(str(e)) from None


def _set(value):
    return isinstance(value, str) and value.strip() != ""


def code_folder(dev, args, settings, repo):
    """(code, note, problem): the Code folder to write as `code_root`, or None. A set `code_root` is kept (None, no
    note). --code, else the folder above the iSaya-Suite repo; never the user folder itself or a drive root."""
    if _set(settings.get("code_root")):
        return None, None, None
    if args.code:
        code = Path(expand(os.path.expanduser(args.code), dev.env))
        if not code.is_absolute():
            return None, None, f"the Code folder (--code) must be a full path, got {code}"
        if not code.is_dir():
            return None, None, f"the Code folder {code} does not exist"
    else:
        code = Path(repo).parent
    user = ev(dev.env, "USERPROFILE")
    if (user and key(code) == key(user)) or code.parent == code:
        if args.code:
            return None, None, f"the Code folder {code} is the user folder or a drive root: choose the folder that holds the repos"
        return None, "the Code folder is not set (iSaya-md's Code section needs it): pass --code PATH", None
    if not inside(repo, code):
        return code, f"the iSaya-Suite repo {repo} is not inside the Code folder {code}", None
    return code, None, None


def folders(dev, args, settings):
    """(home, data, problem): the private folder and the data folder. home: --home, else device.json, else asked
    (a dry run shows the suggestion instead of asking)."""
    home = args.home or (settings.get("home") if _set(settings.get("home")) else None)
    suggest = Path(ev(dev.env, "USERPROFILE") or "C:\\Users\\you") / "iSaya"
    if home is None and args.dry_run:
        dev.say("Note", f"the private iSaya folder is not set yet: the plan shows {suggest} (setup asks; --home chooses)")
        home = str(suggest)
    if home is None and dev.tty:
        ask = ("Your private iSaya folder: the place for your own data. Setup makes it for you.\n"
               f"  Press Enter to use {suggest}, or type another full path: ")
        while home is None:
            try:
                answer = dev.ask(ask).strip().strip('"')
            except (EOFError, KeyboardInterrupt):
                dev.out("")
                return None, None, "no private iSaya folder was given"
            if answer and not Path(expand(os.path.expanduser(answer), dev.env)).is_absolute():
                dev.out(f'  "{answer}" is not a full path. A full path looks like {suggest}.')
            else:
                home = answer or str(suggest)
    if home is None:
        return None, None, (f"the private iSaya folder is not set: run setup at a terminal, or pass --home PATH "
                            f"(for example {suggest})")
    home = Path(expand(os.path.expanduser(str(home)), dev.env))
    if not home.is_absolute():
        return None, None, f"the private iSaya folder must be a full path, got {home}"
    data = Path(settings["data"]) if _set(settings.get("data")) else home / "Data"
    return home, data, None


# ---------- your name for the apps ----------
def display_name(dev, args, data):
    """(name, problem): the name to save in the data folder ("" keeps iSaya), or None when there is nothing to save: it was
    answered before, or nobody can answer now (iSaya Terminal asks when it first opens)."""
    from isaya_core import displayname
    if args.name is not None:
        try:
            name = displayname.clean(args.name)
        except ValueError as e:
            return None, f"--name: {e}"
        return (None if displayname.asked(data) and displayname.name(data) == name else name), None
    if displayname.asked(data):
        return None, None
    if args.dry_run or not dev.tty:
        dev.say("Note", "the apps are called iSaya until you choose a name (--name, or iSaya Terminal asks when it first opens)")
        return None, None
    while True:
        try:
            return displayname.clean(dev.ask('Your name for the apps, for example Nova for "Nova Terminal" (Enter keeps iSaya): ')), None
        except ValueError as e:
            dev.out(str(e))
        except (EOFError, KeyboardInterrupt):
            dev.out("")
            return None, None


# ---------- shortcuts ----------
def wants_desktop(dev, args, wanted, where):
    """Whether the apps also get icons on the desktop: the option, else asked (default no). Not asked when all are there."""
    from isaya_core import shortcuts
    if args.desktop is not None:
        return args.desktop
    there = {link.app_id for link in shortcuts.ours(where.get("desktop")).values()}
    if all(link.app_id in there for link in wanted.values()):
        return False  # nothing to add; plan() repairs them anyway
    if args.dry_run:
        dev.say("Note", "setup asks whether you want icons on the desktop too (--desktop adds them)")
        return False
    return dev.tty and yes(dev, "Icons on the desktop too? [y/N]: ")


def shortcut_steps(dev, plan, repo, args):
    """The Start menu entries and desktop icons that are missing or point at an old place."""
    from isaya_core import shortcuts
    try:
        python, why = dev.lasting_python()
        if python is None:
            plan.problems.append(f"no shortcuts: {why}. Run setup with the Python you use every day")
            return
        wanted = shortcuts.specs(repo, python)
        if not wanted:
            return
        where = dev.shortcut_folders()
        changes = shortcuts.plan(wanted, where, wants_desktop(dev, args, wanted, where))
    except (shortcuts.ShortcutError, OSError) as e:
        plan.problems.append(f"the shortcuts could not be looked up: {e}")
        return
    for c in changes:
        if c.action in ("make", "repair"):
            plan.steps.append(Step("shortcut", c.text, values=c))
        elif c.action == "foreign":
            dev.say("Note", c.text)
    if ev(dev.env, "CLAUDECODE") and any(s.kind == "shortcut" for s in plan.steps):
        dev.say("Note", "setup runs inside Claude Code: its desktop app can keep new Start menu files to itself. If the icons do not "
                        "show up, run setup once more in a PowerShell window")


def remove_shortcuts(dev, args):
    """--remove-shortcuts: takes our shortcuts away (Start menu, desktop), names the pins, and does nothing else."""
    from isaya_core import shortcuts
    try:
        changes = shortcuts.plan_removal(dev.shortcut_folders())
    except (shortcuts.ShortcutError, OSError) as e:
        dev.out(f"The shortcuts could not be looked up: {e}. Nothing was changed.")
        return 1
    todo, pins = [c for c in changes if c.action == "remove"], [c for c in changes if c.action == "unpin"]
    dev.out("Plan:" if todo else "No iSaya shortcuts in the Start menu or on the desktop.")
    for c in todo:
        dev.out(f"  - {c.text}")
    for c in pins:
        dev.say("By hand", c.text)
    if args.dry_run or not todo:
        if todo:
            dev.out("Dry run: nothing was changed.")
        return 0
    if not args.yes:
        if not dev.tty:
            dev.out("Only the plan was shown: there is no terminal to ask. Add --yes to go ahead. Nothing was changed.")
            return 3
        if not yes(dev, "Remove them? [y/N]: "):
            dev.out("Nothing was changed.")
            return 0
    return 1 if execute(dev, [Step("shortcut", c.text, values=c) for c in todo], dry=False) else 0


# ---------- plugins ----------
def tool_names(folder):
    """(marketplace name, [plugin names]) from a local marketplace clone's marketplace.json.
    Raises ValueError when the file is missing or cannot be used."""
    f = Path(folder) / ".claude-plugin" / "marketplace.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
        names = [p["name"] for p in data["plugins"]]
        market = data["name"]
        if not isinstance(market, str) or not names or not all(isinstance(n, str) for n in names):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError(f"{f} cannot be read as a marketplace") from None
    bad = [n for n in [market, *names] if not PLUGIN_NAME.fullmatch(n)]
    if bad:  # the names go on a `claude` command line: where claude is a .cmd, cmd.exe would read & | < > in them
        raise ValueError(f"{f} names {bad[0]!r}: a marketplace or plugin name may hold only letters, digits, . _ - "
                         "(and starts with a letter or digit)")
    return market, names


def claude_state(dev, claude):
    """({marketplace name: entry}, {installed plugin ids}) from Claude Code (read-only queries). Raises ValueError."""
    lists = []
    for args in (("plugin", "marketplace", "list", "--json"), ("plugin", "list", "--json")):
        code, out, err = dev.run([claude, *args], capture=True, timeout=120)
        try:
            if code != 0:
                raise ValueError
            data = json.loads(out)
            if not isinstance(data, list):
                raise ValueError
        except ValueError:
            raise ValueError(f"claude {' '.join(args)} gave no usable answer ({(err or out).strip()[:200] or code})") from None
        lists.append(data)
    markets = {m["name"]: m for m in lists[0] if isinstance(m, dict) and isinstance(m.get("name"), str)}
    installed = {p["id"] for p in lists[1] if isinstance(p, dict) and isinstance(p.get("id"), str)}
    return markets, installed


def same_market(entry, source):
    """True when a registered marketplace entry comes from `source` (a local folder Path, or the GitHub repo name)."""
    if isinstance(source, Path):
        return entry.get("source") == "directory" and bool(entry.get("path")) and key(entry["path"]) == key(source)
    return entry.get("source") == "github" and str(entry.get("repo", "")).lower() == source.lower()


# ---------- the plan ----------
class Step:
    """One thing setup will do: its kind, a line for the plan, the command and folder (or the values it writes)."""
    def __init__(self, kind, text, cmd=None, cwd=None, values=None):
        self.kind, self.text, self.cmd, self.cwd, self.values = kind, text, cmd, cwd, values


def quote(cmd):
    """A command as one string, quoted for Windows."""
    return subprocess.list2cmdline([str(c) for c in cmd])


class Plan:
    """What setup will do (`steps`), what is left for you (`manual`) and what blocks it (`problems`)."""
    def __init__(self):
        self.steps = []      # what setup will do, in order
        self.manual = []     # commands for you to run (a step left out on purpose or one that cannot run)
        self.problems = []   # what makes the run end with exit code 1


def device_steps(dev, plan, settings, home, data, code=None):
    """The device.json keys that are missing and the data folder's marker."""
    from isaya_core import places
    missing = {k: str(v) for k, v in (("home", home), ("data", data), ("code_root", code))
               if v is not None and not _set(settings.get(k))}
    if missing:
        what = " and ".join(f'"{k}" = {v}' for k, v in missing.items())
        plan.steps.append(Step("device", f"write {what} to {dev.device_file}", values=missing))
    if not (Path(data) / places.MARKER).is_file():
        plan.steps.append(Step("mark", f"make {data} the data folder (create it if needed, add {places.MARKER})",
                               values={"data": str(data)}))


def build_plan(dev, repo, args, claude, settings, home, data, code=None, name=None):
    """Work out the plan from what this device already has: device.json, app installs, plugins."""
    plan = Plan()
    device_steps(dev, plan, settings, home, data, code)
    if name is not None:  # after the data folder is made and marked
        shown = name or "iSaya"
        plan.steps.append(Step("name", f'call the apps "{shown} Terminal", "{shown} md" and "{shown} db"',
                               values={"name": name, "data": str(data)}))

    for name, (script, *rest) in INSTALLS.items():
        app = repo / "Apps" / name
        if not (app / script).is_file():
            plan.problems.append(f"{app / script} is missing: is this a full clone of the iSaya-Suite repo?")
            continue
        cmd = [dev.python, script, *rest] + (["--vault", args.vault] if args.vault else [])
        plan.steps.append(Step("install", f"run {name}'s own install: {quote(['python', script, *rest])}"
                                          + (f" --vault {args.vault}" if args.vault else "")
                                          + " (it does only what is missing)", cmd, cwd=app))

    shortcut_steps(dev, plan, repo, args)

    if args.plugins_from:
        source = Path(args.plugins_from)
        try:
            market, plugins = tool_names(source)
        except ValueError as e:
            plan.problems.append(str(e))
            return plan
    else:
        source, market, plugins = GITHUB, MARKET, list(PLUGINS)

    def by_hand():
        return [quote(["claude", "plugin", "marketplace", "add", str(source), "--scope", "user"])] + [
            quote(["claude", "plugin", "install", f"{p}@{market}", "--scope", "user"]) for p in plugins]
    if args.no_plugins or not claude:
        if not claude and not args.no_plugins:
            plan.problems.append("Claude Code (claude) is not found: install it, then run setup again for the plugins")
        plan.manual += by_hand()
        return plan
    try:
        markets, installed = claude_state(dev, claude)
    except ValueError as e:
        plan.problems.append(str(e))
        return plan
    entry = markets.get(market)
    if entry is not None and not same_market(entry, source):
        where = entry.get("path") or entry.get("repo") or entry.get("url") or entry.get("source")
        plan.problems.append(f'Claude Code already has a marketplace "{market}" from {where}, not from {source}: left '
                             "alone (remove it with claude plugin marketplace remove, then run setup again)")
        return plan
    if entry is None:
        plan.steps.append(Step("market", f"add the marketplace {market} ({source})",
                               [claude, "plugin", "marketplace", "add", str(source), "--scope", "user"]))
    for p in plugins:
        if f"{p}@{market}" not in installed:
            plan.steps.append(Step("plugin", f"install the plugin {p}@{market}",
                                   [claude, "plugin", "install", f"{p}@{market}", "--scope", "user"]))
    return plan


# ---------- run ----------
def report(dev, repo, home, data, git_v, claude_v, code=None):
    """Print the checks: Python, the repo, the private and data folders, Git, Claude Code, Chrome."""
    dev.say("Python", f"{sys.version.split()[0]} at {dev.python} (the Terminal's hooks will use this one)")
    dev.say("iSaya-Suite repo", str(repo))
    for name in APPS:
        dev.say(f"  {name}", "here" if (repo / "Apps" / name).is_dir() else "missing")
    dev.say("Private folder", str(home) if home else "not set yet")
    dev.say("  Data", str(data) if data else "not set yet")
    dev.say("Code folder", str(code) if code else "not set")
    dev.say("Git", git_v or "not found")
    dev.say("Claude Code", claude_v or "not found")
    found = browsers(dev.env, dev.which)
    for name, *_ in BROWSERS:
        dev.say(name, str(found[name]) if found[name] else "not found")


def browser_notes(dev):
    """A warning when no Chrome is found (the apps look in the same places)."""
    if not any(browsers(dev.env, dev.which).values()):
        return ["no Chrome found: the apps open their window in it (Chrome only)"]
    return []


def write_device(dev, values):
    """Adds the missing keys to device.json under the core's lock; a key that is set by now is kept."""
    from isaya_core import settings, store
    f = Path(dev.device_file)
    f.parent.mkdir(parents=True, exist_ok=True)
    with store.locked(f.parent / settings.LOCK_FILE, "settings"):
        current = read_device(dev)
        for k, v in values.items():
            if not _set(current.get(k)):
                current[k] = v
        store.write_whole(f, current)


def execute(dev, steps, dry):
    """Runs the steps in order. Returns the number of steps not done."""
    from isaya_core import displayname, places, shortcuts, store
    not_done = 0
    for step in steps:
        if dry and step.kind != "install":
            dev.say("Dry run", step.text)
            continue
        if step.kind in ("device", "mark", "name", "shortcut"):
            try:
                if step.kind == "device":
                    write_device(dev, step.values)
                elif step.kind == "shortcut":
                    shortcuts.apply([step.values])
                elif step.kind == "name":
                    displayname.save(step.values["name"], step.values["data"])
                else:
                    places.mark_data_folder(step.values["data"])
                code = 0
            except (OSError, ValueError, places.PlacesError, shortcuts.ShortcutError, store.StoreError) as e:
                dev.out(str(e))
                code = 1
        elif step.kind == "install":
            dev.out(f"--- {step.text}")
            code = dev.run(step.cmd + (["--dry-run"] if dry else []), cwd=str(step.cwd), capture=False,
                           timeout=None if dev.tty else 600)[0]
            dev.out("---")
        else:
            code, out, err = dev.run(step.cmd, capture=True, timeout=300)
            if code != 0 and (err or out).strip():
                dev.out((err or out).strip()[-600:])
        if code == 0:
            dev.say("Dry run" if dry else "Done", step.text)
        else:
            not_done += 1
            dev.say("Failed", f"{step.text} (exit code {code})")
    return not_done


def main(argv=None, core_dir=None, dev=None):
    """Entry point: check, show the plan, ask once, do the steps; returns the exit code (3 = only the plan)."""
    ap = argparse.ArgumentParser(prog="setup.py", description="Set up iSaya on this device (decisions 0006, 0012).")
    ap.add_argument("--dry-run", action="store_true", help="show the plan and the apps' own dry runs; write nothing")
    ap.add_argument("--yes", action="store_true", help="go ahead without asking (needed without a terminal)")
    ap.add_argument("--home", metavar="PATH", help="your private iSaya folder (data and vault go in it)")
    ap.add_argument("--code", metavar="PATH", help="the folder that holds your code repos (default: the folder above this repo)")
    ap.add_argument("--name", metavar="TEXT", help='your name for the apps: "Nova" makes "Nova Terminal"; iSaya keeps the names as they are')
    ap.add_argument("--vault", metavar="PATH", help="turn the Terminal's vault on in this folder (passed to its install)")
    desk = ap.add_mutually_exclusive_group()
    desk.add_argument("--desktop", action="store_true", default=None, help="icons on the desktop too, without asking")
    desk.add_argument("--no-desktop", action="store_false", dest="desktop", help="no icons on the desktop, without asking")
    ap.add_argument("--remove-shortcuts", action="store_true",
                    help="only take iSaya's shortcuts away again (Start menu and desktop); nothing else is changed")
    ap.add_argument("--plugins-from", metavar="FOLDER", help="add a local clone of isaya-plugins instead of GitHub")
    ap.add_argument("--no-plugins", action="store_true", help="install no plugins; print the claude commands instead")
    args = ap.parse_args(argv)
    dev = dev or Device()
    if args.remove_shortcuts:
        return remove_shortcuts(dev, args)
    repo = find_repo(core_dir or CORE_DIR)
    if repo is None:
        dev.out(f"Setup runs from a clone of the iSaya-Suite repo, with Libs\\isaya-core next to Apps\\. This core is in "
                f"{core_dir or CORE_DIR}. Nothing was changed.")
        return 1
    try:
        settings = read_device(dev)
    except ValueError as e:
        dev.out(f"{e}. Nothing was changed.")
        return 1
    code, code_note, code_problem = code_folder(dev, args, settings, repo)  # first: it asks nothing
    if code_problem:
        dev.out(f"{code_problem[0].upper()}{code_problem[1:]}. Nothing was changed.")
        return 1
    home, data, why = folders(dev, args, settings)
    warned = [code_note] if code_note else []
    if home is not None:
        for name, folder in (("private iSaya folder", home), ("data folder", data)):
            refused, w = place_problems(folder, dev.env, dev.documents(dev.env))
            if refused:
                dev.out(f"The {name} {folder} cannot be used: {'; '.join(refused)}. Choose another folder (for example "
                        f"{Path(ev(dev.env, 'USERPROFILE') or 'C:/Users/you') / 'iSaya'}) and run setup again. "
                        "Nothing was changed.")
                return 1
            if name.startswith("private"):
                warned += w
    chosen, name_problem = display_name(dev, args, data) if home is not None else (None, None)
    if name_problem:
        dev.out(f"{name_problem} Nothing was changed.")
        return 1
    git, claude = dev.which("git"), dev.which("claude")
    git_v = version_of(dev, git) if git else None
    claude_v = version_of(dev, claude) if claude else None
    dev.out(f"iSaya setup{' (dry run: nothing is written)' if args.dry_run else ''}")
    report(dev, repo, home, data, git_v, claude_v, settings.get("code_root") if _set(settings.get("code_root")) else code)
    plan = build_plan(dev, repo, args, claude if claude_v else None, settings, home, data, code, chosen) if home else Plan()
    if why:
        plan.problems.insert(0, why)
    for w in warned + browser_notes(dev):
        dev.say("Note", w)
    if not git_v and not args.plugins_from and not args.no_plugins:
        dev.say("Note", "Git is not found: Claude Code needs it to add the marketplace from GitHub")
    hook_problem = hook_python_problem(dev) if any(s.kind == "install" for s in plan.steps) else None
    if hook_problem:
        dev.say("Hook Python", f"{dev.python}: {hook_problem}")
    dev.out("")
    dev.out("Plan:" if plan.steps else "Plan: nothing to do.")
    for i, step in enumerate(plan.steps, 1):
        dev.out(f"  {i}. {step.text}")
    if plan.manual:
        dev.out("To run by hand (setup leaves these out):")
        for c in plan.manual:
            dev.out(f"  {c}")
    for p in plan.problems:
        dev.say("Problem", p)
    bad = 1 if plan.problems else 0
    if args.dry_run:
        execute(dev, plan.steps, dry=True)
        dev.out("Dry run: nothing was changed.")
        return 1 if (bad or hook_problem) else 0
    if not plan.steps:
        return bad
    if hook_problem:
        if not dev.tty:
            dev.out(f"Stopped: the Terminal's hooks would run with {dev.python} ({hook_problem}). Run setup with the "
                    "Python you use every day (not a virtual environment). Nothing was changed.")
            return 1
        if not yes(dev, "Use this Python for the Terminal's hooks anyway? [y/N]: "):
            dev.out("Nothing was changed.")
            return 0
    if not args.yes:
        if not dev.tty:
            dev.out("Only the plan was shown: there is no terminal to ask. Run setup again with --yes to go ahead "
                    "(add --home PATH for the private folder, --vault PATH to turn the Terminal's vault on). "
                    "Nothing was changed.")
            return 3
        if not yes(dev, "Go ahead? [y/N]: "):
            dev.out("Nothing was changed.")
            return 0
    not_done = execute(dev, plan.steps, dry=False)
    dev.out("")
    dev.out(f"Setup finished: {len(plan.steps) - not_done} of {len(plan.steps)} steps done."
            + (" See the problems above." if bad else ""))
    return 1 if (not_done or bad) else 0


def yes(dev, prompt):
    """Ask a yes/no question; anything but y or yes, or no answer, counts as no."""
    try:
        return dev.ask(prompt).strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        dev.out("")
        return False


if __name__ == "__main__":
    why = runtime_problem()
    if why:
        print(why)
        sys.exit(1)
    for stream in (sys.stdout, sys.stderr):  # a name in any script never stops setup where the output cannot show it (a pipe)
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    sys.exit(main())
