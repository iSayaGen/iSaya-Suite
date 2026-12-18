"""tools/boot.py: the bootstrap every app copies. Fake cores live in tmp_path; Git, the question and the
terminal are stubs, so nothing here reaches the network or the real isaya-core folder."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

BOOT = Path(__file__).resolve().parent.parent / "tools" / "boot.py"


def _boot_module():
    spec = importlib.util.spec_from_file_location("isaya_boot_under_test", BOOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_core(folder, api="(1, 0)"):
    package = Path(folder) / "isaya_core"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text(f"API = {api}\n", encoding="utf-8")
    return Path(folder)


class _Stdin:
    def __init__(self, tty):
        self.tty = tty
        self.closed = False

    def isatty(self):
        return self.tty


def _never(*args, **kwargs):
    raise AssertionError("must not be called")


@pytest.fixture
def boot(tmp_path, monkeypatch):
    """A fresh boot module; no real isaya_core on sys.path or in sys.modules; no $ISAYA_CORE; no terminal;
    a question or a subprocess fails the test."""
    for name in [n for n in sys.modules if n == "isaya_core" or n.startswith("isaya_core.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "path", [p for p in sys.path if not (Path(p or ".") / "isaya_core").is_dir()])
    monkeypatch.delenv("ISAYA_CORE", raising=False)
    monkeypatch.setattr(sys, "stdin", _Stdin(False))
    monkeypatch.setattr("builtins.input", _never)
    monkeypatch.setattr(subprocess, "run", _never)
    return _boot_module()


@pytest.fixture
def layout(tmp_path):
    """<tmp>/root/Apps/app is the repo; the default core folder is <tmp>/root/Libs/isaya-core."""
    repo = tmp_path / "root" / "Apps" / "app"
    repo.mkdir(parents=True)
    return repo, (tmp_path / "root" / "Libs" / "isaya-core").resolve()


def _origin(module):
    return Path(module.__file__).resolve().parent.parent


# --- finding the core -------------------------------------------------------------------

def test_found_via_env_var(boot, layout, tmp_path, monkeypatch):
    repo, default = layout
    core = _make_core(tmp_path / "elsewhere")
    _make_core(default)  # the env var wins over the default folder
    monkeypatch.setenv("ISAYA_CORE", str(core))
    module = boot.load("App", (1, 0), repo)
    assert _origin(module) == core.resolve()
    assert boot.last_error is None


def test_env_var_expands_home_and_variables_like_local_json(boot, layout, tmp_path, monkeypatch):
    repo, default = layout
    core = _make_core(tmp_path / "home" / "Libs" / "isaya-core")
    _make_core(default)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CORE_TEST_ROOT", str(tmp_path / "home"))
    for value in ("~/Libs/isaya-core", "%CORE_TEST_ROOT%/Libs/isaya-core", "$CORE_TEST_ROOT/Libs/isaya-core"):
        monkeypatch.setenv("ISAYA_CORE", value)
        assert _origin(boot.load("App", (1, 0), repo)) == core.resolve(), value
        boot.load("App", (1, 0), repo)  # loading twice from the same folder is fine


def test_found_via_local_json(boot, layout, tmp_path):
    repo, _ = layout
    core = _make_core(tmp_path / "from-json")
    settings = tmp_path / "data" / "local.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"core": str(core), "port": 1}), encoding="utf-8")
    assert _origin(boot.load("App", (1, 0), repo, local_json=[settings])) == core.resolve()


def test_found_next_to_the_app(boot, layout):
    repo, default = layout
    _make_core(default)
    assert _origin(boot.load("App", (1, 0), repo)) == default


def test_empty_env_var_counts_as_unset(boot, layout, monkeypatch):
    repo, default = layout
    _make_core(default)
    monkeypatch.setenv("ISAYA_CORE", "   ")
    assert _origin(boot.load("App", (1, 0), repo)) == default


def test_relative_env_var_is_ignored(boot, layout, monkeypatch):
    repo, default = layout
    _make_core(default)
    monkeypatch.setenv("ISAYA_CORE", "some/relative")
    assert _origin(boot.load("App", (1, 0), repo)) == default


def test_first_existing_local_json_is_read(boot, layout, tmp_path):
    repo, _ = layout
    core = _make_core(tmp_path / "second")
    second = tmp_path / "b" / "local.json"
    second.parent.mkdir()
    second.write_text(json.dumps({"core": str(core)}), encoding="utf-8")
    module = boot.load("App", (1, 0), repo, local_json=[tmp_path / "a" / "local.json", second])
    assert _origin(module) == core.resolve()


def test_single_local_json_path_is_accepted(boot, layout, tmp_path):
    repo, _ = layout
    core = _make_core(tmp_path / "one")
    settings = tmp_path / "local.json"
    settings.write_text(json.dumps({"core": str(core)}), encoding="utf-8")
    assert _origin(boot.load("App", (1, 0), repo, local_json=settings)) == core.resolve()


def test_missing_local_json_goes_on(boot, layout, tmp_path):
    repo, default = layout
    _make_core(default)
    assert _origin(boot.load("App", (1, 0), repo, local_json=[tmp_path / "none.json"])) == default


@pytest.mark.parametrize("content", ["{broken", "[1, 2]", json.dumps({"core": 5}), json.dumps({"core": ""})])
def test_unusable_local_json_goes_on(boot, layout, tmp_path, content):
    repo, default = layout
    _make_core(default)
    settings = tmp_path / "local.json"
    settings.write_text(content, encoding="utf-8")
    assert _origin(boot.load("App", (1, 0), repo, local_json=[settings])) == default


def test_broken_local_json_is_reported(boot, layout, tmp_path):
    repo, _ = layout
    settings = tmp_path / "local.json"
    settings.write_text("{broken", encoding="utf-8")
    with pytest.raises(boot.CoreMissing) as caught:
        boot.load("App", (1, 0), repo, local_json=[settings])
    assert "could not be read" in caught.value.message
    assert str(settings) in caught.value.message


def test_relative_core_in_local_json_is_ignored(boot, layout, tmp_path):
    repo, default = layout
    _make_core(default)
    _make_core(tmp_path / "rel")
    settings = tmp_path / "local.json"
    settings.write_text(json.dumps({"core": "rel"}), encoding="utf-8")
    assert _origin(boot.load("App", (1, 0), repo, local_json=[settings])) == default


def test_path_is_appended_once_and_at_the_end(boot, layout):
    repo, default = layout
    _make_core(default)
    before = list(sys.path)
    boot.load("App", (1, 0), repo)
    boot.load("App", (1, 0), repo)
    assert sys.path[:len(before)] == before
    assert sys.path[len(before):] == [str(default)]


# --- failures -----------------------------------------------------------------------------

def test_core_missing_names_every_step_and_the_clone_command(boot, layout, tmp_path):
    repo, default = layout
    with pytest.raises(boot.CoreMissing) as caught:
        boot.load("App", (1, 0), repo, local_json=[tmp_path / "local.json"])
    text = caught.value.message
    assert text.startswith("App cannot start")
    assert "$ISAYA_CORE: not set" in text
    assert "no local.json found" in text
    assert str(default) in text
    assert "git clone https://github.com/iSayaGen/iSaya-Suite" in text and "Clone the whole repo" in text
    assert boot.last_error is caught.value
    assert len(caught.value.tried) == 3


def test_env_var_to_missing_core_does_not_fall_back(boot, layout, tmp_path, monkeypatch):
    repo, default = layout
    _make_core(default)
    monkeypatch.setenv("ISAYA_CORE", str(tmp_path / "gone"))
    with pytest.raises(boot.CoreMissing) as caught:
        boot.load("App", (1, 0), repo)
    assert str(tmp_path / "gone") in caught.value.message
    assert "fix it or clear it" in caught.value.message


def test_wrong_major(boot, layout):
    repo, default = layout
    _make_core(default, "(2, 0)")
    with pytest.raises(boot.CoreMismatch) as caught:
        boot.load("App", (1, 0), repo)
    assert "API 1.0" in caught.value.message and "API 2.0" in caught.value.message


def test_older_major(boot, layout):
    repo, default = layout
    _make_core(default, "(1, 4)")
    with pytest.raises(boot.CoreMismatch):
        boot.load("App", (2, 0), repo)


def test_minor_too_low(boot, layout):
    repo, default = layout
    _make_core(default, "(1, 0)")
    with pytest.raises(boot.CoreMismatch) as caught:
        boot.load("App", (1, 2), repo)
    assert "pull" in caught.value.message


def test_higher_minor_is_fine(boot, layout):
    repo, default = layout
    _make_core(default, "(1, 3)")
    assert boot.load("App", (1, 2), repo).API == (1, 3)


@pytest.mark.parametrize("api", ["None", "'1.0'", "(1,)", "(1, True)"])
def test_invalid_api_is_a_mismatch(boot, layout, api):
    repo, default = layout
    _make_core(default, api)
    with pytest.raises(boot.CoreMismatch):
        boot.load("App", (1, 0), repo)


def test_core_that_fails_to_import(boot, layout):
    repo, default = layout
    _make_core(default)
    (default / "isaya_core" / "__init__.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    with pytest.raises(boot.CoreMismatch) as caught:
        boot.load("App", (1, 0), repo)
    assert "boom" in caught.value.message


def test_already_imported_from_another_folder(boot, layout, tmp_path, monkeypatch):
    repo, default = layout
    _make_core(default)
    other = _make_core(tmp_path / "other")
    monkeypatch.syspath_prepend(str(other))
    import isaya_core  # noqa: F401  the wrong copy, loaded first
    with pytest.raises(boot.CoreMismatch) as caught:
        boot.load("App", (1, 0), repo)
    assert "already loaded" in caught.value.message


def test_another_copy_earlier_on_the_path(boot, layout, tmp_path, monkeypatch):
    repo, default = layout
    _make_core(default)
    monkeypatch.syspath_prepend(str(_make_core(tmp_path / "earlier")))
    with pytest.raises(boot.CoreMismatch) as caught:
        boot.load("App", (1, 0), repo)
    assert "earlier on the import path" in caught.value.message


def _core_modules():
    return sorted(n for n in sys.modules if n == "isaya_core" or n.startswith("isaya_core."))


@pytest.mark.parametrize("case", ["wrong api", "fails to import", "earlier on the path"])
def test_a_failed_load_leaves_no_core_behind(boot, layout, tmp_path, monkeypatch, case):
    """After a wrong-API or wrong-folder result, isaya_core is not importable from what the load added."""
    repo, default = layout
    _make_core(default, "(2, 0)" if case == "wrong api" else "(1, 0)")
    (default / "isaya_core" / "sub.py").write_text("X = 1\n", encoding="utf-8")
    if case == "wrong api":
        (default / "isaya_core" / "__init__.py").write_text("from . import sub\nAPI = (2, 0)\n", encoding="utf-8")
    elif case == "fails to import":
        (default / "isaya_core" / "__init__.py").write_text("from . import sub\nraise RuntimeError('boom')\n",
                                                             encoding="utf-8")
    else:
        monkeypatch.syspath_prepend(str(_make_core(tmp_path / "earlier")))
    before = list(sys.path)
    with pytest.raises(boot.CoreMismatch):
        boot.load("App", (1, 0), repo)
    assert sys.path == before and str(default) not in sys.path
    assert _core_modules() == []


def test_a_core_loaded_before_the_call_is_left_alone(boot, layout, monkeypatch):
    repo, default = layout
    _make_core(default, "(1, 0)")
    monkeypatch.syspath_prepend(str(default))
    import isaya_core  # noqa: F401  the right folder, loaded by someone else first
    with pytest.raises(boot.CoreMismatch):
        boot.load("App", (1, 2), repo)  # minor too low
    assert _core_modules() == ["isaya_core"] and str(default) in sys.path


def test_bad_need_raises_value_error(boot, layout):
    repo, default = layout
    _make_core(default)
    with pytest.raises(ValueError):
        boot.load("App", "1.0", repo)


def test_missing_core_with_a_terminal_still_never_asks_or_clones(boot, layout, monkeypatch, capsys):
    repo, default = layout
    monkeypatch.setattr(sys, "stdin", _Stdin(True))  # input() and subprocess.run fail the test if called
    with pytest.raises(boot.CoreMissing) as caught:
        boot.load("App", (1, 0), repo)
    assert "git clone https://github.com/iSayaGen/iSaya-Suite" in caught.value.message
    assert not default.exists()
    assert capsys.readouterr().err == ""


def test_existing_empty_default_is_reported_and_left_alone(boot, layout):
    repo, default = layout
    default.mkdir(parents=True)
    (default / "keep.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(boot.CoreMissing) as caught:
        boot.load("App", (1, 0), repo)
    assert "exists but holds no isaya_core" in caught.value.message
    assert sorted(p.name for p in default.iterdir()) == ["keep.txt"]


# --- quiet mode ---------------------------------------------------------------------------

def test_quiet_missing_never_prompts_or_prints(boot, layout, monkeypatch, capsys):
    repo, default = layout
    monkeypatch.setattr(sys, "stdin", _Stdin(True))  # even with a terminal
    assert boot.load("App", (1, 0), repo, quiet=True) is None
    assert isinstance(boot.last_error, boot.CoreMissing)
    assert "git clone" in boot.last_error.message
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""
    assert not default.exists()


def test_quiet_mismatch_returns_none(boot, layout):
    repo, default = layout
    _make_core(default, "(2, 0)")
    assert boot.load("App", (1, 0), repo, quiet=True) is None
    assert isinstance(boot.last_error, boot.CoreMismatch)


def test_quiet_success_clears_the_last_error(boot, layout):
    repo, default = layout
    assert boot.load("App", (1, 0), repo, quiet=True) is None
    _make_core(default)
    assert boot.load("App", (1, 0), repo, quiet=True).API == (1, 0)
    assert boot.last_error is None


@pytest.mark.parametrize("need", ["1.0", (1,), None, (1, -1)])
def test_quiet_bad_need_does_not_raise(boot, layout, need):
    repo, _ = layout
    assert boot.load("App", need, repo, quiet=True) is None
    assert isinstance(boot.last_error, boot.CoreError)


def test_quiet_never_raises_on_unexpected_errors(boot, layout, monkeypatch):
    repo, _ = layout

    def broken(*args, **kwargs):
        raise OSError("disk gone")

    monkeypatch.setattr(boot, "_find", broken)
    assert boot.load("App", (1, 0), repo, quiet=True) is None
    assert "disk gone" in boot.last_error.message
    assert boot.load(None, (1, 0), None, local_json=5, quiet=True) is None


def test_quiet_core_that_fails_to_import(boot, layout):
    repo, default = layout
    _make_core(default)
    (default / "isaya_core" / "__init__.py").write_text("raise SystemError('boom')\n", encoding="utf-8")
    assert boot.load("App", (1, 0), repo, quiet=True) is None
    assert "boom" in boot.last_error.message


# --- the file itself ------------------------------------------------------------------------

def test_boot_file_is_lf_and_neutral():
    raw = BOOT.read_bytes()
    assert b"\r\n" not in raw
    text = raw.decode("utf-8")
    for word in ("iSaya-md", "iSaya-db", "iSaya-Terminal", "isaya_md", "isaya_db"):
        assert word not in text, word


def test_boot_imports_only_the_standard_library():
    import ast
    tree = ast.parse(BOOT.read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names and names <= set(sys.stdlib_module_names), names - set(sys.stdlib_module_names)


# ---------- report: why an app did not start ----------
def test_report_goes_to_stderr(boot, capsys):
    boot.report("App", "Port taken.")
    assert capsys.readouterr().err == "Port taken.\n"


def test_report_from_a_shortcut_shows_a_message(boot, capsys, monkeypatch):
    shown = []
    monkeypatch.setattr(boot, "_message", lambda title, text: shown.append((title, text)))
    boot.report("App", "Chrome is missing.", window=True)
    assert shown == [("App", "Chrome is missing.")] and capsys.readouterr().err == ""


def test_report_falls_back_to_stderr(boot, capsys, monkeypatch):
    def broken(title, text):
        raise OSError("no windows here")
    monkeypatch.setattr(boot, "_message", broken)
    boot.report("App", "Reason.", window=True)
    assert "Reason." in capsys.readouterr().err


def test_report_without_any_console_is_quiet(boot, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)  # pythonw
    boot.report("App", "Reason.")


def test_no_test_shows_a_real_message(boot):
    with pytest.raises(RuntimeError):
        boot._message("App", "Reason.")
