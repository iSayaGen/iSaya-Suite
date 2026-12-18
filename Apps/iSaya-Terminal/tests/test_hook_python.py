"""The Python that `isaya.py install` writes into the hooks: never a venv that belongs to another program.
Every path here is a temp folder with made-up files; the real settings.json and Pythons are never used."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
import install as claude  # noqa: E402
import isaya  # noqa: E402

V311 = (3, 11, 9)
OTHER = {"type": "command", "command": "C:/tools/node.exe", "args": ["C:/tools/lint-hook.js"]}  # someone else's hook


def exe(folder):
    p = Path(folder) / "python.exe"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"")
    return p


def make_venv(tmp_path, home):
    venv = tmp_path / "other-program" / "venv"
    py = exe(venv / "Scripts")
    (venv / "pyvenv.cfg").write_text(f"home = {home}\nversion_info = 3.11\n", encoding="utf-8")
    return venv, py


# ---------- hook_python(): which Python ----------
def test_outside_a_venv_the_running_python_is_used(tmp_path):
    py = exe(tmp_path / "Python311")
    assert isaya.hook_python(str(py), str(py.parent), str(py.parent), str(py), V311) == (py, "")


def test_in_a_venv_its_base_python_is_used(tmp_path):
    base = exe(tmp_path / "base")
    venv, py = make_venv(tmp_path, base.parent)
    chosen, note = isaya.hook_python(str(py), str(venv), str(base.parent), str(base), V311)
    assert chosen == base and note == f"base of the venv {venv}"


def test_the_base_path_is_kept_as_given_never_resolved(tmp_path):
    """uv's cpython-3.11-... is a link to cpython-3.11.15-...: the link name must stay in settings.json."""
    exe(tmp_path / "base")
    venv, py = make_venv(tmp_path, tmp_path / "base")
    given = str(tmp_path / "base" / ".." / "base" / "python.exe")
    chosen, _ = isaya.hook_python(str(py), str(venv), str(tmp_path / "base"), given, V311)
    assert str(chosen) == str(Path(given)) and ".." in chosen.parts


def test_without_a_base_executable_pyvenv_cfg_home_is_used(tmp_path):
    base = exe(tmp_path / "base")
    venv, py = make_venv(tmp_path, base.parent)
    for base_executable in ("", str(py), str(tmp_path / "gone" / "python.exe")):
        chosen, note = isaya.hook_python(str(py), str(venv), str(base.parent), base_executable, V311)
        assert (chosen, note) == (base, f"base of the venv {venv}"), base_executable


def test_a_venv_without_a_known_base_is_refused(tmp_path):
    venv = tmp_path / "venv"
    py = exe(venv / "Scripts")  # no pyvenv.cfg
    chosen, why = isaya.hook_python(str(py), str(venv), str(tmp_path / "base"), "", V311)
    assert chosen is None and "base Python could not be found" in why


def test_python_older_than_3_11_is_refused(tmp_path):
    py = exe(tmp_path / "Python310")
    chosen, why = isaya.hook_python(str(py), str(py.parent), str(py.parent), str(py), (3, 10, 4))
    assert chosen is None and "needs Python 3.11 or newer; this is 3.10.4" in why and "py -3.11 isaya.py install" in why


def test_a_python_that_does_not_exist_is_refused(tmp_path):
    gone = tmp_path / "gone" / "python.exe"
    chosen, why = isaya.hook_python(str(gone), str(gone.parent), str(gone.parent), str(gone), V311)
    assert chosen is None and "does not exist" in why


def test_the_version_guard_runs_before_the_core_is_loaded():
    """An old Python must see the clear line, not an import error from the core."""
    src = (ROOT / "isaya.py").read_text(encoding="utf-8")
    assert src.index("if sys.version_info < (3, 11):") < src.index("import core_boot")


# ---------- install / status with a chosen Python ----------
@pytest.fixture
def settings(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(isaya, "SETTINGS", f)
    monkeypatch.setattr(isaya, "interactive", lambda: False)
    monkeypatch.setattr(isaya, "default_vault", lambda: tmp_path / "Vaults" / "iSaya-Vault")
    return f


def test_install_writes_the_base_python_into_every_isaya_hook(settings, tmp_path, monkeypatch, capsys):
    base = exe(tmp_path / "base")
    monkeypatch.setattr(isaya, "hook_python", lambda: (base, "base of the venv C:/x/venv"))
    old = {"hooks": {"PostToolUse": [{"hooks": [OTHER]}],
                     "Stop": [{"hooks": [{"type": "command", "command": "C:/x/venv/Scripts/python.exe",
                                          "args": [(isaya.paths.APP / "hook.py").as_posix()]}]}]}}
    settings.write_text(json.dumps(old), encoding="utf-8")
    assert isaya.main(["install"]) == 0
    out = capsys.readouterr().out
    assert f"Hooks' Python  {base} (base of the venv C:/x/venv)" in out
    data = json.loads(settings.read_text(encoding="utf-8"))
    ours = claude.installed(data, isaya.paths.APP)
    assert len(ours) == len(claude.EVENTS) and {h["command"] for _, h in ours} == {base.as_posix()}
    assert "C:/x/venv" not in json.dumps(ours)
    assert data["hooks"]["PostToolUse"][0] == {"hooks": [OTHER]}  # someone else's hook is untouched


def test_dry_run_shows_the_python_and_the_swap(settings, tmp_path, monkeypatch, capsys):
    base = exe(tmp_path / "base")
    monkeypatch.setattr(isaya, "hook_python", lambda: (base, ""))
    before = json.dumps(claude.install({}, isaya.paths.APP, "C:/x/venv/Scripts/python.exe"))
    settings.write_text(before, encoding="utf-8")
    assert isaya.main(["install", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"Hooks' Python  {base}\n" in out
    assert "- Stop" in out and "C:/x/venv/Scripts/python.exe" in out and f"+ Stop                 {base.as_posix()}" in out
    assert settings.read_text(encoding="utf-8") == before


def test_a_refused_python_writes_nothing(settings, monkeypatch, capsys):
    settings.write_text('{"outputStyle": "x"}', encoding="utf-8")
    raw = settings.read_bytes()
    made = []
    monkeypatch.setattr(isaya, "hook_python", lambda: (None, "iSaya Terminal needs Python 3.11 or newer; this is 3.10.4"))
    monkeypatch.setattr(isaya, "make_folders", lambda dry: made.append(dry))
    for args in (["install"], ["install", "--dry-run"]):
        assert isaya.main(args) == 1
    out = capsys.readouterr().out
    assert out.count("Stopped, nothing written: iSaya Terminal needs Python 3.11 or newer") == 2
    assert settings.read_bytes() == raw and made == [] and not (settings.parent / "skills").exists()


def test_status_names_the_hooks_python_and_warns_about_a_venv(settings, tmp_path, monkeypatch, capsys):
    venv, py = make_venv(tmp_path, tmp_path / "base")
    settings.write_text(json.dumps(claude.install({}, isaya.paths.APP, str(py))), encoding="utf-8")
    assert isaya.main(["status"]) == 0
    out = capsys.readouterr().out
    assert f"Hooks' Python  {py.as_posix()} (in a venv: run install again to use its base Python)" in out


def test_status_says_when_the_hooks_python_is_gone(settings, tmp_path, capsys):
    gone = (tmp_path / "gone" / "python.exe").as_posix()
    settings.write_text(json.dumps(claude.install({}, isaya.paths.APP, gone)), encoding="utf-8")
    assert isaya.main(["status"]) == 0
    assert f"Hooks' Python  {gone} (not found)" in capsys.readouterr().out
