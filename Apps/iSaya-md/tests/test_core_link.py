"""isaya-core is how md gets the walk rules, the vault and the design. Without the core: a clear message (normal mode) or a status line
(quiet mode). Without the Terminal: no module of any Terminal folder is imported."""
import json
import os
import subprocess
import sys

import pytest

from conftest import REPO, write
from isaya_md import core_boot, corelink
from isaya_md.app import App
from isaya_md.settings import Settings


def test_the_app_never_runs_without_the_core_also_when_started_detached(tmp_path, monkeypatch):
    """run.py stops before the app is built; App itself refuses too, so no code path has to handle a missing core."""
    monkeypatch.setenv("ISAYA_CORE", str(tmp_path / "no-core"))
    monkeypatch.setattr(corelink, "interactive", lambda: False)
    with pytest.raises(core_boot.CoreError):
        App(Settings(home=tmp_path / "home", terminal=tmp_path / "nothing", workbench=tmp_path / "workbench"))


def test_normal_mode_raises_the_full_message(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_CORE", str(tmp_path / "no-core"))
    monkeypatch.setattr(corelink, "interactive", lambda: True)
    with pytest.raises(core_boot.CoreError) as e:
        App(Settings(home=tmp_path / "home", terminal=tmp_path / "nothing"))
    assert "isaya-core" in e.value.message and "ISAYA_CORE" in e.value.message


def run(code, env_extra):
    return subprocess.run([sys.executable, "-I", "-c", code], cwd=REPO, env={**os.environ, **env_extra}, capture_output=True, text=True, timeout=120)


def test_run_py_stops_with_a_clear_message_when_the_core_is_missing(tmp_path):
    code = ("import sys; sys.path.insert(0, '.'); sys.stdin = type('T', (), {'isatty': lambda self: True})(); "
            "import run; sys.exit(run.main(['serve']))")
    done = run(code, {"ISAYA_CORE": str(tmp_path / "no-core"), "ISAYA_MD_HOME": str(tmp_path / "h")})
    assert done.returncode == 1 and "isaya-core" in done.stderr and "ISAYA_CORE" in done.stderr


def test_no_module_of_a_terminal_folder_is_loaded_without_the_terminal(tmp_path):
    """ISAYA_TERMINAL points at a missing folder: starting and using the app imports nothing from any Terminal folder,
    and the Later inbox still works through the core (here: an empty temp data folder)."""
    workbench = tmp_path / "Workbench"
    write(workbench / "l.md", "# L\n")
    write(tmp_path / "h" / "local.json", json.dumps({"workbench": str(workbench)}))
    code = """
import sys, json, os
sys.path.insert(0, '.')
import run
run._core(quiet=True)  # the core first, as run.py does: the app's modules import it
import isaya_md.design
isaya_md.design.LIVE_URL = 'http://127.0.0.1:9'  # a closed port: this child never asks the user's own running Terminal
from isaya_md.app import App
a = App()
a.tick(); a.status(); a.design.now(); a.index.current(); a.changes()
later = a.terminal.later_open()
def terminal_file(m):  # a Terminal folder is one that holds launch.py next to its package isaya_terminal
    f = getattr(m, '__file__', None)
    d = os.path.dirname(f) if f else ''
    return bool(f) and any(os.path.isfile(os.path.join(p, 'launch.py')) and os.path.isdir(os.path.join(p, 'isaya_terminal')) for p in (d, os.path.dirname(d)))
bad = [n for n, m in list(sys.modules.items()) if terminal_file(m)]
names = [n for n in ('isaya_terminal', 'launch', 'server', 'hook', 'isaya') if n in sys.modules]
print(json.dumps([bad, names, later, [f['name'] for f in a.index.current().files]]))
"""
    (tmp_path / "t").mkdir()  # the system temp folder of the run lies elsewhere: a Workbench inside it would be refused
    # every folder the child could read or write is its own: the run-wide ones (ISAYA_DATA, ISAYA_HOME, ISAYA_VAULT, device.json) are
    # shared with other tests, and the check below (an empty Later inbox, exactly one listed file) must not depend on what they left there
    alone = {"ISAYA_DATA": str(tmp_path / "data"), "ISAYA_HOME": str(tmp_path / "terminal-data"), "ISAYA_CACHE": str(tmp_path / "cache"),
             "ISAYA_VAULT": str(tmp_path / "vault"), "ISAYA_CORE_HOME": str(tmp_path / "core-home")}
    done = run(code, {"ISAYA_TERMINAL": str(tmp_path / "missing-terminal"), "ISAYA_MD_HOME": str(tmp_path / "h"), "TEMP": str(tmp_path / "t"), "TMP": str(tmp_path / "t"), **alone})
    assert done.returncode == 0, done.stderr
    bad, names, later, files = json.loads(done.stdout.strip().splitlines()[-1])
    assert bad == [] and names == [] and later == [] and files == ["l.md"]


def test_without_the_core_run_py_says_why_in_one_line_and_starts_nothing(tmp_path):
    """The app's modules import isaya-core, so run.py loads it first. Without it: one line on stderr, exit 1, no traceback;
    `run.py pin` (an agent) and a detached start (the Terminal, which shows the line in its health list) alike."""
    env = {"ISAYA_CORE": str(tmp_path / "no-core"), "ISAYA_MD_HOME": str(tmp_path / "h")}
    for argv in (["pin", "0123abcd", "done"], ["serve"]):
        code = (f"import sys; sys.path.insert(0, '.'); import run; run.corelink.interactive = lambda: False; "
                f"sys.exit(run.main({argv!r}))")  # started detached: no one to answer
        done = subprocess.run([sys.executable, "-I", "-c", code], cwd=REPO, env={**os.environ, **env}, capture_output=True, text=True,
                              timeout=120, stdin=subprocess.DEVNULL)  # detached: no console to answer on
        lines = [line for line in done.stderr.splitlines() if line.strip()]
        assert done.returncode == 1 and len(lines) == 1 and "isaya-core" in lines[0] and "Traceback" not in done.stderr, done.stderr
        assert not done.stdout.strip()
        assert "isaya_md.app" not in done.stderr


def test_a_fresh_device_with_no_terminal_and_no_data_folder_still_works(tmp_path, monkeypatch, core):
    """terminal None (nothing found) and no ISAYA_HOME or %APPDATA% iSaya folder: the Terminal's data folder is still the iSaya folder in
    %APPDATA% (never the app folder, nothing made), and nothing is an error."""
    for name in ("ISAYA_HOME", "ISAYA_CACHE", "ISAYA_TERMINAL", "ISAYA_VAULT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(core.places, "CORE_DIR", tmp_path / "nolibs" / "isaya-core")
    monkeypatch.setattr(core.places, "temp_roots", lambda: ())  # tmp_path itself lies in temp
    workbench = tmp_path / "Workbench"
    write(workbench / "l.md", "# L\n")
    app = App(Settings(home=tmp_path / "home", terminal=None, workbench=workbench))
    assert app.terminal.folders().data == tmp_path / "roaming" / "iSaya"
    status = app.status()
    assert status["terminal"]["found"] is False and "device.json" in status["terminal"]["reason"]
    assert app.design.now()["default"] is True
    assert [f["name"] for f in app.index.current().files] == ["l.md"]
    app.tick()
    app.changes()
    assert not (tmp_path / "roaming" / "iSaya").exists()  # iSaya-md never makes the Terminal's folder
