"""Checks for the Claude Code installer (adapters/claude_code/install.py) and `isaya.py install / uninstall`.
Every test works on a temporary settings.json; the real one is never touched."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
import install as claude  # noqa: E402
import isaya  # noqa: E402

APP = ROOT
PY = r"C:\Python311\python.exe"
OTHER = {"type": "command", "command": "node", "args": ["C:/tools/lint-hook.js"]}  # someone else's hook


def test_install_into_empty_settings():
    s = claude.install({}, APP, PY)
    assert list(s["hooks"]) == claude.EVENTS
    for ev in claude.EVENTS:
        h = s["hooks"][ev][0]["hooks"][0]
        assert h["args"] == [(APP / "hook.py").as_posix()] and h["async"] is True and h["command"] == Path(PY).as_posix()
    assert "launch.py" not in json.dumps(s)  # the dashboard is opened from its shortcut, not by Claude Code


def test_install_twice_changes_nothing():
    once = claude.install({}, APP, PY)
    assert claude.install(once, APP, PY) == once


def test_install_keeps_other_settings_and_hooks():
    s = {"permissions": {"allow": ["Bash(ls)"]}, "enabledPlugins": {"x@y": True},
         "hooks": {"PostToolUse": [{"matcher": "Write", "hooks": [OTHER]}], "PreToolUse": [{"hooks": [OTHER]}]}}
    new = claude.install(s, APP, PY)
    assert new["permissions"] == s["permissions"] and new["enabledPlugins"] == s["enabledPlugins"]
    assert new["hooks"]["PreToolUse"] == [{"hooks": [OTHER]}]
    assert new["hooks"]["PostToolUse"][0] == {"matcher": "Write", "hooks": [OTHER]}
    assert s["hooks"]["PostToolUse"] == [{"matcher": "Write", "hooks": [OTHER]}]  # the input is not changed


def app_copy(folder):
    """A folder that holds the Terminal's own scripts (a moved or second copy of the app)."""
    folder.mkdir(parents=True)
    for name in claude.OWN_FILES:
        (folder / name).write_text("", encoding="utf-8")
    return folder


def test_install_replaces_entries_from_another_copy_of_the_app(tmp_path):
    moved = app_copy(tmp_path / "old place" / "Terminal")
    old = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python", "args": [(moved / "hook.py").as_posix()]}]}]}}
    new = claude.install(old, APP, PY)
    assert len(new["hooks"]["Stop"]) == 1 and new["hooks"]["Stop"][0]["hooks"][0]["args"] == [(APP / "hook.py").as_posix()]


def before_0016(app):
    """The entries as installed before ecosystem decision 0016: hook.py on every event, launch.py at session start."""
    s = claude.install({}, app, PY)
    s["hooks"]["SessionStart"].append({"hooks": [claude._entry(PY, Path(app) / "launch.py", 15)]})
    return s


def test_install_takes_the_old_session_start_launcher_away(capsys):
    old = before_0016(APP)
    old["hooks"]["SessionStart"].append({"hooks": [OTHER]})
    new = claude.install(old, APP, PY)
    assert "launch.py" not in json.dumps(new) and {"hooks": [OTHER]} in new["hooks"]["SessionStart"]
    assert len(claude.installed(new, APP)) == len(claude.EVENTS)
    assert claude.remove(old, APP) == {"hooks": {"SessionStart": [{"hooks": [OTHER]}]}}


def test_status_names_an_old_session_start_launcher(settings, capsys):
    settings.write_text(json.dumps(before_0016(APP)), encoding="utf-8")
    isaya.main(["status"])
    out = capsys.readouterr().out
    assert f"{len(claude.EVENTS)}/{len(claude.EVENTS)} events" in out and "at session start (launch.py)" in out


def test_the_hooks_of_a_moved_folder_that_is_gone_are_replaced(tmp_path, settings, capsys):
    gone = tmp_path / "old place" / "iSaya-Terminal"  # never made: nothing on disk says what it was
    old = before_0016(gone)
    old["hooks"]["Stop"].insert(0, {"hooks": [OTHER]})
    new = claude.install(old, APP, PY)
    assert "old place" not in json.dumps(new) and {"hooks": [OTHER]} in new["hooks"]["Stop"]
    assert claude.remove(old, APP) == {"hooks": {"Stop": [{"hooks": [OTHER]}]}}
    settings.write_text(json.dumps(old), encoding="utf-8")
    isaya.main(["status"])
    assert "entries point at another folder" in capsys.readouterr().out


def test_a_missing_folder_alone_never_makes_a_hook_ours(tmp_path):
    """Another program whose folder is gone: not on every event, or not registered the way this installer does it."""
    gone = tmp_path / "gone" / "iSaya-Terminal"
    some = {"hooks": {ev: [{"hooks": [claude._entry(PY, gone / "hook.py", 10)]}] for ev in claude.EVENTS[:-1]}}
    assert claude.remove(some, APP) == some
    other_shape = {"hooks": {ev: [{"hooks": [{**claude._entry(PY, gone / "hook.py", 10), "timeout": 30}]}] for ev in claude.EVENTS}}
    assert claude.remove(other_shape, APP) == other_shape
    node = {"hooks": {ev: [{"hooks": [claude._entry("node", gone / "hook.py", 10)]}] for ev in claude.EVENTS}}
    assert claude.remove(node, APP) == node


def test_a_folder_that_is_still_there_is_not_gone(tmp_path):
    """The same entries, but the folder exists and is not a copy of the Terminal: another app's, left alone."""
    here = tmp_path / "other-app"
    here.mkdir()
    (here / "hook.py").write_text("", encoding="utf-8")
    theirs = claude.install({}, here, PY)
    assert claude.gone_copies(theirs) == frozenset() and claude.remove(theirs, APP) == theirs


def test_one_line_commands_are_recognised(tmp_path):
    a, b = app_copy(tmp_path / "apps" / "x"), app_copy(tmp_path / "My Apps" / "y z")
    assert claude.is_ours({"command": f"python {a.as_posix()}/hook.py"}, APP)
    assert claude.is_ours({"command": "python", "args": [f"{b.as_posix()}/launch.py"]}, APP)
    assert claude.is_ours({"command": f"python {APP.as_posix()}/hook.py"}, APP)
    assert not claude.is_ours({"command": "python C:/other/hook.py"}, APP)  # someone else's hook.py
    assert not claude.is_ours(OTHER, APP)


def test_other_isaya_apps_hooks_are_never_taken_for_ours(tmp_path):
    """A folder name with "isaya" in it (iSaya-md, an isaya-* plugin) or the old live-desk name is not enough."""
    for name in ("iSaya-md", "isaya-progress", "live-desk", "iSaya-Terminal"):
        d = tmp_path / name
        d.mkdir()
        (d / "hook.py").write_text("", encoding="utf-8")
        assert not claude.is_ours({"command": "python", "args": [(d / "hook.py").as_posix()]}, APP)
    theirs = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python",
                                            "args": [(tmp_path / "iSaya-md" / "hook.py").as_posix()]}]}]}}
    assert claude.remove(theirs, APP) == theirs


def test_entries_with_odd_args_are_not_a_crash():
    assert not claude.is_ours({"command": "python", "args": None}, APP)
    assert not claude.is_ours({"command": "python", "args": []}, APP)


def test_uninstall_removes_only_ours():
    s = claude.install({"hooks": {"PostToolUse": [{"hooks": [OTHER]}]}, "outputStyle": "x"}, APP, PY)
    back = claude.remove(s, APP)
    assert back == {"hooks": {"PostToolUse": [{"hooks": [OTHER]}]}, "outputStyle": "x"}
    assert claude.remove(claude.install({}, APP, PY), APP) == {}  # nothing left: no empty "hooks"


# ---------- reading and writing the file ----------
@pytest.fixture
def settings(tmp_path, monkeypatch):
    f = tmp_path / "settings.json"
    monkeypatch.setattr(isaya, "SETTINGS", f)
    # never the vault question here, even under `pytest -s` in a terminal, and never the real suggested folder
    monkeypatch.setattr(isaya, "interactive", lambda: False)
    monkeypatch.setattr(isaya, "default_vault", lambda: tmp_path / "Vaults" / "iSaya-Vault")
    return f


def test_dry_run_writes_nothing(settings):
    settings.write_text('{"outputStyle": "x"}', encoding="utf-8")
    assert isaya.main(["install", "--dry-run"]) == 0
    assert json.loads(settings.read_text(encoding="utf-8")) == {"outputStyle": "x"}


def test_install_writes_a_backup_and_valid_json(settings):
    settings.write_text('{"outputStyle": "x"}', encoding="utf-8")
    assert isaya.main(["install"]) == 0
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data["outputStyle"] == "x" and len(claude.installed(data, isaya.paths.APP)) == len(claude.EVENTS)
    assert (settings.parent / ("settings.json" + claude.BACKUP_SUFFIX)).read_text(encoding="utf-8") == '{"outputStyle": "x"}'
    installed = settings.read_text(encoding="utf-8")
    assert isaya.main(["uninstall"]) == 0
    assert json.loads(settings.read_text(encoding="utf-8")) == {"outputStyle": "x"}
    # the first backup (from before iSaya) is kept for good; the latest one holds the settings just before this change
    assert (settings.parent / ("settings.json" + claude.BACKUP_SUFFIX)).read_text(encoding="utf-8") == '{"outputStyle": "x"}'
    assert (settings.parent / ("settings.json" + claude.LAST_SUFFIX)).read_text(encoding="utf-8") == installed


def test_broken_settings_are_never_overwritten(settings, capsys):
    settings.write_text('{"hooks": ', encoding="utf-8")
    assert isaya.main(["install"]) == 1
    assert settings.read_text(encoding="utf-8") == '{"hooks": ' and "nothing written" in capsys.readouterr().out


def test_write_refuses_when_the_file_changed_meanwhile(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text("{}", encoding="utf-8")
    data, text, mtime = claude.read(f)
    f.write_text('{"changed": true}', encoding="utf-8")
    import os
    os.utime(f, (mtime + 5, mtime + 5))
    with pytest.raises(claude.Changed):  # a RuntimeError: the mod switches retry on it, install reports it
        claude.write(f, {"new": 1}, text, mtime)
    assert json.loads(f.read_text(encoding="utf-8")) == {"changed": True}
    assert not (tmp_path / "settings.json.isaya-tmp").exists()  # nothing left behind


def test_status_runs(settings, capsys):
    assert isaya.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "Your data" in out and "0/8 events" in out and "Skills" in out


def test_status_survives_a_hook_entry_with_empty_args(settings, capsys):
    s = claude.install({}, isaya.paths.APP, PY)
    s["hooks"]["Stop"][0]["hooks"][0]["args"] = []
    s["hooks"]["Stop"][0]["hooks"][0]["command"] = f"python {(isaya.paths.APP / 'hook.py').as_posix()}"
    settings.write_text(json.dumps(s), encoding="utf-8")
    assert isaya.main(["status"]) == 0
    assert "Hooks" in capsys.readouterr().out


# ---------- skills (only /note is shipped) ----------
def test_install_adds_the_skills_with_the_app_folder_filled_in(settings):
    settings.write_text("{}", encoding="utf-8")
    assert isaya.main(["install"]) == 0
    note = (settings.parent / "skills" / "note" / "SKILL.md").read_text(encoding="utf-8")
    assert str(isaya.paths.APP) in note and "{{ISAYA_APP}}" not in note and claude.SKILL_MARK in note
    assert "{{ISAYA_CORE}}" not in note and "python -m isaya_core.notes add" in note
    assert str(Path(isaya.paths.CORE.__file__).resolve().parent.parent) in note  # the core this app runs on
    assert {a for a, _ in claude.plan_skills(settings.parent / "skills", isaya.paths.APP)} == {"same"}  # second run: nothing to do


def test_a_users_own_skill_of_the_same_name_is_left_alone(settings):
    settings.write_text("{}", encoding="utf-8")
    mine = settings.parent / "skills" / "note" / "SKILL.md"
    mine.parent.mkdir(parents=True)
    mine.write_text("---\nname: note\n---\nmy own note skill", encoding="utf-8")
    assert isaya.main(["install"]) == 0 and isaya.main(["uninstall"]) == 0
    assert mine.read_text(encoding="utf-8") == "---\nname: note\n---\nmy own note skill"


def test_uninstall_removes_isayas_skills(settings):
    settings.write_text("{}", encoding="utf-8")
    isaya.main(["install"])
    assert isaya.main(["uninstall"]) == 0
    assert not (settings.parent / "skills" / "note").exists()


def test_the_note_skill_is_never_written_without_the_core_folder():
    with pytest.raises(RuntimeError, match="Nothing was installed"):
        claude.skill_texts("C:/app", core="")
    assert "C:/core" in claude.skill_texts("C:/app", core="C:/core")["note"]
