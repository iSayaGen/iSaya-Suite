r"""The Terminal on isaya-core: the core is really used, the writer and the core's reader agree on projects.json, and the
two scripts Claude Code runs (hook.py on every event, launch.py at session start) stay harmless without a usable core.
Every folder is a temp folder; the subprocesses get their own temp data folder."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from isaya_terminal import paths  # noqa: E402
from isaya_terminal import projects_registry as pr  # noqa: E402
from isaya_core import places, projects, vault  # noqa: E402

STOP = {"hook_event_name": "Stop", "session_id": "11111111-aaaa-4bbb-8ccc-000000000001", "cwd": r"C:\work\demo",
        "last_assistant_message": "done"}


def test_paths_takes_its_folders_from_the_core():
    assert paths.CORE is not None and paths.CORE_ERROR is None
    assert paths.FOLDERS == places.terminal_folders(app=paths.APP)
    assert (paths.DATA, paths.CACHE, paths.CLAUDE, paths.CLAUDE_APP) == paths.FOLDERS[:2] + paths.FOLDERS[3:5]
    assert paths.VAULT_UNSET == vault.VAULT_UNSET


def test_local_json_is_looked_for_in_the_data_folder_rule_order(tmp_path):
    env = {"ISAYA_HOME": str(tmp_path / "home"), "APPDATA": str(tmp_path / "roaming")}
    assert paths.local_json_files(env) == [tmp_path / "home" / "local.json", tmp_path / "roaming" / "iSaya" / "local.json",
                                           paths.APP / "local.json"]
    assert paths.local_json_files({}) == [paths.APP / "local.json"]  # old data next to the code


def test_the_registry_writes_what_the_core_reads_back(tmp_path):
    reg = pr.Registry(tmp_path)
    assert reg.resolve(r"C:\work\demo") == "demo" and reg.resolve(r"C:\work\other") == "other"
    reg.rename("demo", "Demo Project")
    data, why = projects.read(tmp_path)
    assert why == "" and data == reg.data() and data["projects"]["demo"]["name"] == "Demo Project"


# ---------- hook.py and launch.py without a usable core ----------
# Runs argv[1] like `python argv[1]` and writes the seconds the script itself took to the file argv[2].
TIMED = """\
import os, runpy, sys, time
script, out = sys.argv[1:]
sys.argv, sys.path[0] = [script], os.path.dirname(script)
start = time.perf_counter()
try:
    runpy.run_path(script, run_name="__main__")
finally:
    with open(out, "w") as f:
        f.write(str(time.perf_counter() - start))
"""
# "Gives up at once": no waiting or retrying (launch.py's wait for the server alone takes 5 s).
AT_ONCE = 4


def run(script, tmp_path, core, stdin=b""):
    """Runs a script with its own temp data folder and ISAYA_CORE = core. (result, seconds, data folder).
    seconds leaves out Python's own start-up, which varies by seconds with a cold cache or antivirus."""
    data = tmp_path / "data"
    data.mkdir()
    env = {**os.environ, "ISAYA_CORE": str(core), "ISAYA_HOME": str(data), "ISAYA_CACHE": str(tmp_path / "cache"),
           "PYTHONDONTWRITEBYTECODE": "1"}
    took = tmp_path / "seconds.txt"
    r = subprocess.run([sys.executable, "-c", TIMED, str(ROOT / script), str(took)], input=stdin, env=env, cwd=tmp_path,
                       capture_output=True, timeout=30)
    return r, float(took.read_text()), data


def fake_core(tmp_path, api):
    folder = tmp_path / "fake-core"
    (folder / "isaya_core").mkdir(parents=True)
    (folder / "isaya_core" / "__init__.py").write_text(f"API = {api!r}\n", encoding="utf-8")
    return folder


def bad_cores(tmp_path):
    return {"missing": tmp_path / "no-core-here", "major 2": fake_core(tmp_path, (2, 0))}


def test_hook_writes_its_event_with_the_core(tmp_path):
    """Control for the tests below: with the real core the same run does write."""
    r, _, data = run("hook.py", tmp_path, Path(paths.CORE.__file__).resolve().parent.parent, json.dumps(STOP).encode())
    assert r.returncode == 0 and (data / "events.jsonl").is_file()


def test_hook_without_a_usable_core_exits_0_and_writes_nothing(tmp_path):
    for name, core in bad_cores(tmp_path).items():
        sub = tmp_path / name.replace(" ", "-")
        sub.mkdir()
        r, seconds, data = run("hook.py", sub, core, json.dumps(STOP).encode())
        assert r.returncode == 0, name
        assert r.stdout == b"" and r.stderr == b"", name
        assert list(data.iterdir()) == [] and not (sub / "cache").exists(), name
        assert seconds < AT_ONCE, (name, seconds)


def run_py(args, tmp_path, core):
    """python <args> with its own temp data folders and ISAYA_CORE = core. The result."""
    env = {**os.environ, "ISAYA_CORE": str(core), "ISAYA_HOME": str(tmp_path / "home"),
           "ISAYA_DATA": str(tmp_path / "shared"), "ISAYA_CACHE": str(tmp_path / "cache"),
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, *args], env=env, cwd=tmp_path, capture_output=True, text=True,
                          encoding="utf-8", timeout=30)


def test_the_note_command_without_a_core_parks_nothing(tmp_path):
    """/note runs: python -m isaya_core.notes add "text" "<cwd>" with PYTHONPATH = the core. A folder without the core: exit 1, nothing made."""
    env = {**os.environ, "PYTHONPATH": str(tmp_path / "no-core"), "ISAYA_DATA": str(tmp_path / "shared"), "ISAYA_HOME": str(tmp_path / "home")}
    r = subprocess.run([sys.executable, "-m", "isaya_core.notes", "add", "an idea", str(tmp_path)], env=env, cwd=tmp_path,
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 1 and "isaya_core" in r.stderr and not (tmp_path / "shared").exists()


def test_importing_notes_without_a_usable_core_is_an_import_error(tmp_path):
    code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
            "try:\n    from isaya_terminal import notes\nexcept ImportError as e:\n    print(type(e).__name__, e)\n")
    for name, core in bad_cores(tmp_path).items():
        sub = tmp_path / name.replace(" ", "-")
        sub.mkdir()
        r = run_py(["-c", code, str(ROOT)], sub, core)
        assert r.returncode == 0 and r.stderr == "", (name, r.stderr)
        assert r.stdout.startswith("ImportError iSaya Terminal cannot start:"), (name, r.stdout)


def test_the_note_command_with_the_core_parks(tmp_path):
    """Control for the test above: with the real core on PYTHONPATH the same command parks the idea (later.json format 1)."""
    (tmp_path / "home").mkdir()
    (tmp_path / "shared").mkdir()
    core = Path(paths.CORE.__file__).resolve().parent.parent
    env = {**os.environ, "PYTHONPATH": str(core), "ISAYA_DATA": str(tmp_path / "shared"), "ISAYA_HOME": str(tmp_path / "home"),
           "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "isaya_core.notes", "add", "an idea", str(tmp_path)], env=env, cwd=tmp_path,
                       capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert (r.returncode, r.stdout) == (0, "Parked in Later: an idea\n"), r.stderr
    assert json.loads((tmp_path / "shared" / "later.json").read_text(encoding="utf-8"))["notes"][0]["text"] == "an idea"


def test_launch_without_a_usable_core_says_why_and_starts_nothing(tmp_path):
    for name, core in bad_cores(tmp_path).items():
        sub = tmp_path / name.replace(" ", "-")
        sub.mkdir()
        r, seconds, data = run("launch.py", sub, core)
        assert r.returncode == 1, name
        lines = r.stderr.decode("utf-8", "replace").strip().splitlines()
        assert r.stdout == b"" and len(lines) > 1, (name, lines)  # the full message: where it looked, what to do
        assert lines[0].startswith("iSaya Terminal cannot start:"), (name, lines)
        assert list(data.iterdir()) == [] and not (sub / "cache").exists(), name
        assert seconds < AT_ONCE, (name, seconds)
