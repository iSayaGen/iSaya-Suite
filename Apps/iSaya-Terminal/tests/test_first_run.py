"""First start (decisions 0006, 0016): the Terminal makes its data folders, never keeps data next to the code,
and `isaya.py install` asks whether to turn the vault on. Every folder here is a temp folder."""
import json
import time
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
import isaya  # noqa: E402
from isaya_terminal import paths  # noqa: E402


def env_for(tmp_path, **extra):
    env = {"APPDATA": str(tmp_path / "roaming"), "LOCALAPPDATA": str(tmp_path / "local")}
    env.update(extra)
    return env


def actions(out):
    return {what: (p, action) for what, p, action, _ in out}


def make_app(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    return app


# ---------- paths.ensure_folders ----------
def test_first_start_makes_both_folders(tmp_path):
    app, env = make_app(tmp_path), env_for(tmp_path)
    out = paths.ensure_folders(env, app)
    assert actions(out) == {"data": (tmp_path / "roaming" / "iSaya", "created"),
                            "cache": (tmp_path / "local" / "iSaya", "created")}
    assert paths.resolve(env, app)[:2] == (tmp_path / "roaming" / "iSaya", tmp_path / "local" / "iSaya")
    assert list(app.iterdir()) == []
    assert {a for _, _, a, _ in paths.ensure_folders(env, app)} == {"exists"}  # a second run changes nothing


def test_files_next_to_the_code_never_stop_the_folders(tmp_path):
    """Data never lives next to the code (decision 0016): files there are neither used nor touched."""
    app, env = make_app(tmp_path), env_for(tmp_path)
    files = {"events.jsonl": b'{"v": 0}\n', "local.json": b'{"core": "D:\\\\c", "vault": "D:\\\\v"}', "pins.json": b"{}"}
    for name, body in files.items():
        (app / name).write_bytes(body)
    (app / "thumbs").mkdir()
    assert actions(paths.ensure_folders(env, app)) == {"data": (tmp_path / "roaming" / "iSaya", "created"),
                                                       "cache": (tmp_path / "local" / "iSaya", "created")}
    assert {name: (app / name).read_bytes() for name in files} == files  # never moved, never rewritten
    assert paths.resolve(env, app)[:2] == (tmp_path / "roaming" / "iSaya", tmp_path / "local" / "iSaya")
    assert paths.local_json_files(env)[-1] == paths.APP / "local.json"  # still read for "core" only


def test_existing_folders_are_left_as_they_are(tmp_path):
    app, env = make_app(tmp_path), env_for(tmp_path)
    mine = tmp_path / "roaming" / "iSaya" / "events.jsonl"
    mine.parent.mkdir(parents=True)
    mine.write_bytes(b"mine\n")
    (app / "events.jsonl").write_bytes(b"old\n")  # the new folder already won: this copy is not looked at
    assert actions(paths.ensure_folders(env, app))["data"] == (mine.parent, "exists")
    assert mine.read_bytes() == b"mine\n" and (app / "events.jsonl").read_bytes() == b"old\n"
    assert sorted(p.name for p in mine.parent.iterdir()) == ["events.jsonl"]


def test_overrides_are_made_only_when_absolute(tmp_path, monkeypatch):
    app = make_app(tmp_path)
    (app / "events.jsonl").write_bytes(b"old\n")  # an override wins over the old place, as in the core's rule
    monkeypatch.chdir(tmp_path)
    env = env_for(tmp_path, ISAYA_HOME=str(tmp_path / "my" / "home"), ISAYA_CACHE="relative-cache")
    out = paths.ensure_folders(env, app)
    assert actions(out) == {"data": (tmp_path / "my" / "home", "created"), "cache": (Path("relative-cache"), "refused")}
    assert "absolute" in out[1][3] and not (tmp_path / "relative-cache").exists()


def test_dry_run_makes_nothing(tmp_path):
    app, env = make_app(tmp_path), env_for(tmp_path)
    assert {a for _, _, a, _ in paths.ensure_folders(env, app, dry=True)} == {"would create"}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["app"]


def test_without_appdata_nothing_is_made(tmp_path):
    app = make_app(tmp_path)
    assert actions(paths.ensure_folders({}, app)) == {"data": (app, "skipped"), "cache": (app, "skipped")}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["app"]


def test_the_folders_in_use_are_worked_out_again(tmp_path, monkeypatch):
    app = make_app(tmp_path)
    for name in ("APP", "DATA", "CACHE", "FOLDERS", "CLAUDE", "CLAUDE_APP"):  # restored after the test
        monkeypatch.setattr(paths, name, getattr(paths, name))
    monkeypatch.setattr(paths, "APP", app)
    monkeypatch.delenv("ISAYA_HOME")
    monkeypatch.delenv("ISAYA_CACHE")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    paths.ensure_folders()
    assert paths.DATA == tmp_path / "roaming" / "iSaya" and paths.CACHE == tmp_path / "local" / "iSaya"
    assert paths.FOLDERS.data == paths.DATA


def test_only_the_starting_terminal_makes_folders():
    """server.py makes them only when started (not on import) and before the modules that take paths.DATA load;
    launch.py before it opens the window; hook.py never (decision 0006)."""
    src = (ROOT / "server.py").read_text(encoding="utf-8")
    call = src.index("paths.ensure_folders()")
    guard = src.rindex('if __name__ == "__main__":', 0, call)
    assert guard > src.index("import paths") and not re.search(r"\n\S", src[guard:call])  # inside that block
    for module in ("import events as", "import notes", "import thumbs", "import design_state", "import providers"):
        assert call < src.index(module), module
    launch = (ROOT / "launch.py").read_text(encoding="utf-8")
    main = launch.index("def main(")
    assert main < launch.index("paths.ensure_folders()", main) < launch.index("launch(a.port)", main)
    assert "ensure_folders" not in (ROOT / "hook.py").read_text(encoding="utf-8")


# ---------- isaya.py install: the vault question ----------
@pytest.fixture
def inst(tmp_path, monkeypatch):
    settings = tmp_path / "claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(isaya, "SETTINGS", settings)
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(paths, "DATA", data)
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    default = tmp_path / "root" / "Vaults" / "iSaya-Vault"
    monkeypatch.setattr(isaya, "default_vault", lambda: default)  # never the real <home>\Vaults
    monkeypatch.setattr(isaya, "interactive", lambda: True)
    answers = []

    def fake_ask(prompt):
        if not answers:
            raise AssertionError(f"unexpected question: {prompt}")
        a = answers.pop(0)
        if isinstance(a, BaseException):
            raise a
        return a

    monkeypatch.setattr(isaya, "ask", fake_ask)
    return SimpleNamespace(tmp=tmp_path, local=data / "local.json", default=default, answers=answers)


@pytest.mark.parametrize("first", ["y", ""])  # Enter alone means yes (decision 0025)
def test_yes_and_enter_turn_the_vault_on_in_the_suggested_folder(inst, first):
    old = json.dumps({"core": "C:\\x\\isaya-core", "session_cwd": {"abc": "C:\\p"}}).encode()
    inst.local.write_bytes(old)
    inst.answers[:] = [first, ""]
    assert isaya.main(["install"]) == 0 and inst.answers == []
    saved = json.loads(inst.local.read_text(encoding="utf-8"))
    assert saved == {"core": "C:\\x\\isaya-core", "session_cwd": {"abc": "C:\\p"}, "vault": str(inst.default)}
    assert (inst.local.parent / "local.json.bak").read_bytes() == old
    assert (inst.default / "store" / "raw").is_dir() and (inst.default / "README.md").is_file()


@pytest.mark.parametrize("answers", [["n"], ["nope"], [EOFError()], ["y", KeyboardInterrupt()]])
def test_no_or_end_of_input_keep_it_off(inst, answers, capsys):
    inst.answers[:] = answers
    assert isaya.main(["install"]) == 0
    assert not inst.local.exists() and not inst.default.exists()
    assert "Vault          off" in capsys.readouterr().out


def _app_folder(tmp):
    return str(paths.APP / "vault")


def _git_tree(tmp):
    (tmp / "repo" / ".git").mkdir(parents=True)
    return str(tmp / "repo" / "vault")


def _full_folder(tmp):
    (tmp / "full").mkdir()
    (tmp / "full" / "photo.jpg").write_bytes(b"x")
    return str(tmp / "full")


def _a_file(tmp):
    (tmp / "afile").write_bytes(b"x")
    return str(tmp / "afile")


@pytest.mark.parametrize("make, why", [(_app_folder, "app folder"), (_git_tree, "git working tree"),
                                       (lambda tmp: "relative\\vault", "full path"),
                                       (_full_folder, "other files"), (_a_file, "a file")])
def test_refused_folders_are_asked_again_then_off(inst, make, why, capsys):
    bad = make(inst.tmp)
    inst.answers[:] = ["y", bad, bad, bad]
    assert isaya.main(["install"]) == 0 and inst.answers == []
    out = capsys.readouterr().out
    assert out.count("Refused:") == 3 and why in out and "nothing written" in out
    assert not inst.local.exists() and not (inst.tmp / "repo" / "vault").exists()
    assert not (inst.tmp / "full" / "store").exists()


def test_onedrive_is_refused(inst, monkeypatch, capsys):
    monkeypatch.setenv("OneDrive", str(inst.tmp / "od"))
    bad = str(inst.tmp / "od" / "vault")
    inst.answers[:] = ["y", bad, bad, bad]
    assert isaya.main(["install"]) == 0
    assert "OneDrive" in capsys.readouterr().out and not inst.local.exists()


def test_a_refused_answer_then_a_good_one(inst):
    inst.answers[:] = ["y", "relative", f'"{inst.tmp / "my vault"}"']  # quotes as pasted from Explorer
    assert isaya.main(["install"]) == 0
    assert json.loads(inst.local.read_text(encoding="utf-8"))["vault"] == str(inst.tmp / "my vault")


def test_an_existing_vault_is_accepted_and_kept(inst):
    old = inst.tmp / "old-vault"
    (old / "store" / "raw").mkdir(parents=True)
    (old / "README.md").write_text("my words", encoding="utf-8")
    inst.answers[:] = ["yes", str(old)]
    assert isaya.main(["install"]) == 0
    assert json.loads(inst.local.read_text(encoding="utf-8"))["vault"] == str(old)
    assert (old / "README.md").read_text(encoding="utf-8") == "my words"


def test_no_question_without_a_terminal(inst, monkeypatch, capsys):
    monkeypatch.setattr(isaya, "interactive", lambda: False)
    assert isaya.main(["install"]) == 0  # fake_ask would fail if asked
    assert "no terminal" in capsys.readouterr().out and not inst.local.exists()


def test_dry_run_asks_nothing_and_writes_nothing(inst, capsys):
    assert isaya.main(["install", "--dry-run"]) == 0
    assert str(inst.default) in capsys.readouterr().out
    assert isaya.main(["install", "--dry-run", "--vault", str(inst.tmp / "v")]) == 0
    assert "would be turned on" in capsys.readouterr().out
    assert not inst.local.exists() and not (inst.tmp / "v").exists() and not inst.default.exists()


def test_a_vault_already_set_is_not_asked(inst, capsys):
    body = json.dumps({"vault": str(inst.tmp / "v")}).encode()
    inst.local.write_bytes(body)
    assert isaya.main(["install"]) == 0
    assert "set in" in capsys.readouterr().out and inst.local.read_bytes() == body


def test_isaya_vault_wins_and_is_not_asked(inst, monkeypatch, capsys):
    monkeypatch.setenv("ISAYA_VAULT", str(inst.tmp / "v"))
    assert isaya.main(["install"]) == 0
    assert "set by ISAYA_VAULT" in capsys.readouterr().out and not inst.local.exists()


def test_a_broken_local_json_is_never_rewritten(inst, capsys):
    inst.local.write_bytes(b"{broken")
    assert isaya.main(["install"]) == 1  # the hooks are in; only the vault step stopped
    assert "not valid JSON" in capsys.readouterr().out
    assert inst.local.read_bytes() == b"{broken" and not (inst.local.parent / "local.json.bak").exists()


def test_the_vault_flag_answers_up_front(inst, monkeypatch):
    monkeypatch.setattr(isaya, "interactive", lambda: False)
    assert isaya.main(["install", "--vault", str(inst.tmp / "v")]) == 0
    assert json.loads(inst.local.read_text(encoding="utf-8"))["vault"] == str(inst.tmp / "v")
    assert (inst.tmp / "v" / "store" / "meta").is_dir()


def test_a_refused_vault_flag_writes_nothing(inst):
    assert isaya.main(["install", "--vault", str(paths.APP / "vault")]) == 1
    assert not inst.local.exists() and not (paths.APP / "vault").exists()


def test_the_vault_flag_goes_with_install_only():
    with pytest.raises(SystemExit):
        isaya.main(["uninstall", "--vault", "C:\\v"])


def test_uninstall_leaves_the_vault_setting_alone(inst):
    body = json.dumps({"vault": str(inst.tmp / "v")}).encode()
    inst.local.write_bytes(body)
    assert isaya.main(["install"]) == 0 and isaya.main(["uninstall"]) == 0
    assert inst.local.read_bytes() == body


def test_the_suggested_folder_is_in_the_private_folder_never_next_to_the_code(tmp_path, monkeypatch):
    monkeypatch.delenv("OneDrive", raising=False)
    monkeypatch.setattr(paths, "APP", tmp_path / "Code" / "iSaya" / "Apps" / "iSaya-Terminal")
    monkeypatch.delenv("ISAYA_ROOT", raising=False)
    assert isaya.default_vault() is None  # no home known (under pytest only $ISAYA_ROOT counts): no suggestion
    monkeypatch.setenv("ISAYA_ROOT", str(tmp_path / "private"))
    assert isaya.default_vault() == tmp_path / "private" / "Vaults" / "iSaya-Vault"
    monkeypatch.setenv("OneDrive", str(tmp_path / "private"))  # a place the checks refuse is never suggested
    assert isaya.default_vault() is None


def test_status_says_when_the_folders_are_unknown(tmp_path, monkeypatch, capsys):
    for name in ("DATA", "CACHE"):
        monkeypatch.setattr(paths, name, None)
    monkeypatch.setattr(isaya, "SETTINGS", tmp_path / "settings.json")
    assert isaya.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "(unknown: APPDATA is not set)" in out and "(unknown: LOCALAPPDATA is not set)" in out


# ---------- the Turn on button ----------
@pytest.fixture
def button(inst, monkeypatch):
    import server
    monkeypatch.setattr(server, "_home", {"asked": False, "path": None, "reason": ""})
    copied = []
    monkeypatch.setattr(server, "vault_round", lambda: copied.append(server.vault_home()[0]))
    inst.server, inst.copied = server, copied
    return inst


def test_the_button_turns_the_vault_on(button):
    button.local.write_text('{"usage_build_skills": ["x"]}', encoding="utf-8")
    assert button.server.vault_offer() == {"on": False, "folder": str(button.default), "reason": ""}
    assert button.server.turn_vault_on(str(button.default)) == (200, {"on": True, "folder": str(button.default), "reason": ""})
    assert json.loads(button.local.read_text(encoding="utf-8")) == {"usage_build_skills": ["x"], "vault": str(button.default)}
    assert button.server.vault_home()[0] == button.default
    for _ in range(100):
        if button.copied:
            break
        time.sleep(0.01)
    assert button.copied == [button.default]  # the first copy at once


def test_the_button_keeps_the_installers_rules(button, monkeypatch):
    for bad in ("", "relative", _app_folder(button.tmp), _git_tree(button.tmp), _full_folder(button.tmp)):
        code, out = button.server.turn_vault_on(bad)
        assert code == 400 and out["error"].startswith("Not this folder")
    button.local.write_text("{broken", encoding="utf-8")
    assert button.server.turn_vault_on(str(button.default))[0] == 503 and button.local.read_text(encoding="utf-8") == "{broken"
    monkeypatch.setenv("ISAYA_VAULT", str(button.tmp / "other"))
    assert button.server.turn_vault_on(str(button.default))[0] == 409 and not button.copied


def test_off_stops_new_copies_and_keeps_the_rest(button, monkeypatch):
    own = button.tmp / "my vault"
    button.local.write_text('{"usage_build_skills": ["x"]}', encoding="utf-8")
    assert button.server.turn_vault_on(str(own))[0] == 200
    (own / "store" / "raw" / "kept.txt").write_text("x")
    assert button.server.turn_vault_off() == (200, {"on": False, "folder": str(own), "reason": ""})  # its own folder is suggested again
    assert button.server.vault_home()[0] is None and (own / "store" / "raw" / "kept.txt").is_file()
    assert json.loads(button.local.read_text(encoding="utf-8")) == {"usage_build_skills": ["x"], "vault_was": str(own)}
    assert button.server.turn_vault_off()[0] == 200  # twice is fine
    assert button.server.turn_vault_on(str(own))[0] == 200
    assert json.loads(button.local.read_text(encoding="utf-8")) == {"usage_build_skills": ["x"], "vault": str(own)}
    monkeypatch.setenv("ISAYA_VAULT", str(own))
    assert button.server.turn_vault_off()[0] == 409


def test_the_page_has_one_place_for_settings():
    page = (paths.APP / "index.html").read_text(encoding="utf-8")
    assert 'id="tSettings"' in page and 'id="tSound"' not in page and page.index("7-board.js") < page.index("8-settings.js")
