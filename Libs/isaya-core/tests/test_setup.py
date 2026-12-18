"""tools/setup.py: the repo, the private folder and device.json all live in tmp_path; Git and Claude Code are a fake
runner. The only real command is a fake isaya.py in the tmp repo, which records how it was called."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parent.parent / "tools" / "setup.py"
FAKE_INSTALL = r'''import json, sys
from pathlib import Path
with open(Path(__file__).with_name("calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "python": sys.executable}) + "\n")
print("fake install", *sys.argv[1:])
'''


def _setup_module():
    spec = importlib.util.spec_from_file_location("isaya_setup_under_test", SETUP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


S = _setup_module()
TOOLS = S.PLUGINS
IDS = {f"{n}@isaya-plugins" for n in TOOLS}
GITHUB_MARKET = [{"name": "isaya-plugins", "source": "github", "repo": "iSayaGen/iSaya-Plugins"}]


def make_repo(base):
    """A clone of the iSaya-Suite repo: Apps (the Terminal with the fake install), Libs\\isaya-core, a .git folder."""
    repo = Path(base) / "Code" / "iSaya"
    (repo / ".git").mkdir(parents=True)
    term = repo / "Apps" / "iSaya-Terminal"
    term.mkdir(parents=True)
    (term / "isaya.py").write_text(FAKE_INSTALL, encoding="utf-8")
    for name in ("iSaya-md", "iSaya-db"):
        (repo / "Apps" / name).mkdir()
    core = repo / "Libs" / "isaya-core"
    core.mkdir(parents=True)
    return repo, core


def make_plugins(base, market="isaya-plugins", plugins=TOOLS):
    """A local clone of the marketplace repo."""
    folder = Path(base) / "Code" / "isaya-plugins"
    (folder / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    (folder / ".claude-plugin" / "marketplace.json").write_text(
        json.dumps({"name": market, "plugins": [{"name": p, "source": f"./plugins/{p}"} for p in plugins]}),
        encoding="utf-8")
    return folder


class Runner:
    """Answers like Git and Claude Code; runs only python commands for real, and only inside tmp."""

    def __init__(self, tmp, markets=None, installed=()):
        self.tmp, self.calls = Path(tmp), []
        self.markets = list(markets or [])
        self.installed = set(installed)

    def __call__(self, cmd, cwd=None, capture=True, timeout=None, extra_env=None):
        cmd = [str(c) for c in cmd]
        self.calls.append((cmd, cwd, extra_env))
        exe = Path(cmd[0]).stem
        rest = cmd[1:]
        if rest == ["--version"]:
            return 0, {"git": "git version 2.45.0", "claude": "2.1.0 (Claude Code)"}.get(exe, "?"), ""
        if exe == "claude" and rest == ["plugin", "marketplace", "list", "--json"]:
            return 0, json.dumps(self.markets), ""
        if exe == "claude" and rest == ["plugin", "list", "--json"]:
            return 0, json.dumps([{"id": i, "scope": "user"} for i in sorted(self.installed)]), ""
        if exe == "claude" and rest[:3] == ["plugin", "marketplace", "add"]:
            src = rest[3]
            if Path(src).is_absolute():
                name = json.loads((Path(src) / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))["name"]
                self.markets.append({"name": name, "source": "directory", "path": src})
            else:
                self.markets.append({"name": "isaya-plugins", "source": "github", "repo": src})
            return 0, "", ""
        if exe == "claude" and rest[:2] == ["plugin", "install"]:
            self.installed.add(rest[2])
            return 0, "", ""
        if cmd[0] == sys.executable:
            assert cwd and Path(cwd).resolve().is_relative_to(self.tmp.resolve()), cwd
            return subprocess.run(cmd, cwd=cwd, timeout=60).returncode, "", ""
        raise AssertionError(f"unexpected command {cmd}")

    def writes(self):
        """Every call that changes something (all but the read-only queries)."""
        return [c for c, _, _ in self.calls if c[1:] != ["--version"] and "--json" not in c]


class World:
    def __init__(self, tmp_path, tty=False, answers=(), venv=False, device=None, names=(), **runner):
        self.tmp = tmp_path
        self.names, self.name_asked = list(names), 0  # answers to the name question, apart from the others; none left: no answer
        self.user = tmp_path / "user"
        self.repo, self.core = make_repo(self.user)
        self.private = self.user / "iSaya"
        self.device_file = tmp_path / "roaming" / "isaya-core" / "device.json"
        if device is not None:
            self.device_file.parent.mkdir(parents=True)
            self.device_file.write_text(device if isinstance(device, str) else json.dumps(device), encoding="utf-8")
        pf = tmp_path / "pf"
        chrome = pf / S.BROWSERS[0][1]
        chrome.parent.mkdir(parents=True)
        chrome.write_text("", encoding="utf-8")
        env = {"USERPROFILE": str(self.user), "ProgramFiles": str(pf), "LOCALAPPDATA": str(tmp_path / "local")}
        self.out, self.asked, self.answers = [], [], list(answers)
        self.run = Runner(tmp_path, **runner)
        self.dev = S.Device(env=env, run=self.run, which=lambda n: str(tmp_path / "bin" / f"{n}.exe"), tty=tty,
                            ask=self._ask, documents=lambda e: [Path(e["USERPROFILE"]) / "Documents"],
                            out=self.out.append, python=sys.executable, venv=venv, device_file=self.device_file,
                            shortcut_folders=lambda: self.menus, lasting=lambda: (Path(sys.executable), ""))
        self.menus = {"start": tmp_path / "Start", "desktop": tmp_path / "Desktop", "taskbar": tmp_path / "TaskBar"}
        for folder in self.menus.values():
            folder.mkdir()

    def _ask(self, prompt):
        if prompt.startswith("Your name for the apps"):
            self.name_asked += 1
            if not self.names:
                raise EOFError
            return self.names.pop(0)
        self.asked.append(prompt)
        return self.answers.pop(0)

    def main(self, *argv, core=None):
        return S.main(list(argv), core_dir=core or self.core, dev=self.dev)

    def text(self):
        return "\n".join(self.out)

    def device(self):
        return json.loads(self.device_file.read_text(encoding="utf-8")) if self.device_file.exists() else None

    def terminal_calls(self):
        f = self.repo / "Apps" / "iSaya-Terminal" / "calls.jsonl"
        return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []

    def home_arg(self):
        return "--home", str(self.private)


# ---------- checks before anything runs ----------
def test_runtime_problem():
    assert "3.11" in S.runtime_problem((3, 10, 2), "win32")
    assert S.runtime_problem((3, 11, 0), "win32") is None
    assert "Windows" in S.runtime_problem((3, 12, 0), "linux")


def test_real_runner_refuses_under_pytest():
    with pytest.raises(RuntimeError):
        S.run_command(["git", "--version"])


def test_expand_reads_registry_style_paths():
    assert S.expand(r"%USERPROFILE%\Documents", {"USERPROFILE": r"C:\Users\x"}) == r"C:\Users\x\Documents"
    assert S.expand(r"%NOPE%\Documents", {}) == r"%NOPE%\Documents"
    assert S.expand(r"%userprofile%\Documents", {"USERPROFILE": r"C:\Users\x"}) == r"C:\Users\x\Documents"


@pytest.mark.parametrize("where", ["Libs-without-Apps", "not-in-Libs"])
def test_not_in_the_repo_layout_stops(tmp_path, where):
    w = World(tmp_path)
    core = tmp_path / ("x/Libs/isaya-core" if where == "Libs-without-Apps" else "elsewhere/isaya-core")
    core.mkdir(parents=True)
    assert w.main("--yes", *w.home_arg(), core=core) == 1
    assert w.run.calls == [] and "clone of the iSaya-Suite repo" in w.text() and w.device() is None


@pytest.mark.parametrize("case", ["env", "name", "documents", "git"])
def test_private_folder_under_onedrive_documents_or_in_a_repo_is_refused(tmp_path, case):
    w = World(tmp_path)
    home = w.private
    if case == "env":
        w.dev.env["OneDrive"] = str(w.user)
    elif case == "name":
        home = tmp_path / "OneDrive - Org" / "iSaya"
    elif case == "documents":
        home = w.user / "Documents" / "iSaya"
    else:
        home = w.repo / "Data-here"  # inside the iSaya-Suite repo
    assert w.main("--yes", "--home", str(home)) == 1
    assert w.run.calls == [] and w.device() is None and not home.exists()
    assert "cannot be used" in w.text() and "Nothing was changed" in w.text()
    if case == "git":
        assert "inside the git repo" in w.text()


def test_private_folder_outside_the_user_folder_is_only_a_note(tmp_path):
    w = World(tmp_path, markets=GITHUB_MARKET, installed=IDS)
    assert w.main("--yes", "--home", str(tmp_path / "elsewhere" / "iSaya")) == 0
    assert "suggests a folder right inside" in w.text()


def test_broken_device_json_stops_and_is_left_alone(tmp_path):
    w = World(tmp_path, device="{broken")
    assert w.main("--yes", *w.home_arg()) == 1
    assert "not valid JSON" in w.text() and w.device_file.read_text(encoding="utf-8") == "{broken"
    assert w.run.calls == []


def test_chrome_outside_program_files_or_on_the_path_gets_no_note(tmp_path):
    w = World(tmp_path)
    w.dev.env["ProgramFiles"] = str(tmp_path / "no-pf")
    local = tmp_path / "local" / S.BROWSERS[0][1]
    local.parent.mkdir(parents=True)
    local.write_text("", encoding="utf-8")
    w.main("--dry-run")
    assert "Chrome" in w.text() and "no Chrome found" not in w.text()
    local.unlink()
    on_path = tmp_path / "bin" / "chrome.exe"
    on_path.parent.mkdir(parents=True, exist_ok=True)
    on_path.write_text("", encoding="utf-8")
    assert S.browsers(w.dev.env, w.dev.which)["Chrome"] == on_path
    on_path.unlink()
    assert S.browsers(w.dev.env, w.dev.which)["Chrome"] is None
    w.out.clear()
    w.main("--dry-run")
    assert "no Chrome found" in w.text()


# ---------- a fresh device ----------
def test_fresh_device_without_terminal_and_yes_only_shows_the_plan(tmp_path):
    w = World(tmp_path)
    assert w.main(*w.home_arg()) == 3
    assert w.run.writes() == [] and w.asked == [] and w.device() is None and not w.private.exists()
    t = w.text()
    assert '"home" = ' in t and '"data" = ' in t and '"code_root" = ' in t and "isaya-data.json" in t
    assert "isaya.py install" in t and "add the marketplace isaya-plugins (iSayaGen/iSaya-Plugins)" in t
    assert t.count("install the plugin") == 3 and "clone" not in t


def test_fresh_device_with_yes_writes_the_folders_installs_and_adds_plugins_in_order(tmp_path):
    w = World(tmp_path)
    assert w.main("--yes", *w.home_arg()) == 0
    assert w.device() == {"home": str(w.private), "data": str(w.private / "Data"), "code_root": str(w.repo.parent)}
    marker = json.loads((w.private / "Data" / "isaya-data.json").read_text(encoding="utf-8"))
    assert marker["format"] == 1
    kinds = ["install" if c[0] == sys.executable else " ".join(c[2:4]) for c in w.run.writes()]
    assert kinds == ["install", "marketplace add"] + ["install " + f"{n}@isaya-plugins" for n in TOOLS]
    assert [c for c in w.run.writes() if c[2:4] == ["marketplace", "add"]][0][4] == "iSayaGen/iSaya-Plugins"
    assert w.terminal_calls() == [{"argv": ["install"], "python": sys.executable}]
    assert IDS <= w.run.installed


def test_without_a_terminal_and_without_home_nothing_is_written(tmp_path):
    w = World(tmp_path)
    assert w.main("--yes") == 1
    assert "private iSaya folder is not set" in w.text() and "--home" in w.text()
    assert w.run.writes() == [] and w.device() is None


@pytest.mark.parametrize("answer, expected", [("", "user/iSaya"), ('"D:\\Mine\\iSaya"', "D:\\Mine\\iSaya")])
def test_at_a_terminal_the_private_folder_is_asked_once(tmp_path, answer, expected):
    w = World(tmp_path, tty=True, answers=[answer, "n"])
    w.main()
    assert w.asked[0].startswith("Your private iSaya folder") and str(w.private) in w.asked[0]
    assert w.asked[1] == "Go ahead? [y/N]: "
    assert expected.replace("/", "\\") in w.text().replace("/", "\\")
    assert w.device() is None  # "n": nothing written


def test_a_private_folder_that_is_only_a_name_is_asked_again(tmp_path):
    w = World(tmp_path, tty=True, answers=["my stuff", "", "n", "n"])
    w.main()
    assert '"my stuff" is not a full path' in w.text() and "Press Enter to use" in w.asked[0] and w.asked[1] == w.asked[0]
    assert str(w.private) in w.text() and w.device() is None


def test_the_ask_ending_without_an_answer_writes_nothing(tmp_path):
    w = World(tmp_path, tty=True)
    w.answers = []
    w.dev.ask = lambda prompt: (_ for _ in ()).throw(EOFError)
    assert w.main() == 1
    assert "no private iSaya folder was given" in w.text() and w.device() is None


# ---------- a device set up before ----------
def test_a_set_device_keeps_its_folders_and_again_changes_nothing(tmp_path):
    w = World(tmp_path)
    assert w.main("--yes", *w.home_arg()) == 0
    first = w.device()
    w.run.calls.clear()
    assert w.main("--yes", "--home", str(tmp_path / "other")) == 0  # --home never replaces a set value
    assert w.device() == first
    assert [c[0] for c in w.run.writes()] == [sys.executable]  # only the Terminal's own install, which checks itself
    assert len(w.terminal_calls()) == 2


def test_a_set_data_folder_is_kept_and_only_marked(tmp_path):
    synced = tmp_path / "Synced" / "Data"
    synced.mkdir(parents=True)
    (synced / "later.json").write_text("{}", encoding="utf-8")
    w = World(tmp_path, device={"data": str(synced), "apps": {"x": "y"}}, markets=GITHUB_MARKET, installed=IDS)
    assert w.main("--yes", *w.home_arg()) == 0
    assert w.device() == {"data": str(synced), "apps": {"x": "y"}, "home": str(w.private), "code_root": str(w.repo.parent)}
    assert (synced / "isaya-data.json").is_file() and (synced / "later.json").read_text(encoding="utf-8") == "{}"
    assert not (w.private / "Data").exists()


# ---------- the name for the apps ----------
def saved_name(w):
    f = w.private / "Data" / "profile.json"
    return json.loads(f.read_text(encoding="utf-8"))["name"] if f.exists() else None


@pytest.mark.parametrize("names, saved, shown", [([" Nova "], "Nova", '"Nova Terminal"'), ([""], "", '"iSaya Terminal"'),
                                                 (["x" * 40, "Nova"], "Nova", "at most 24")])
def test_the_name_is_asked_once_and_saved_after_the_yes(tmp_path, names, saved, shown):
    w = World(tmp_path, tty=True, names=names, answers=["n", "n", "y"], markets=GITHUB_MARKET, installed=IDS)
    w.main(*w.home_arg(), "--no-desktop")
    assert shown in w.text() and saved_name(w) is None  # "n" to the plan: nothing written
    w.names, w.answers = list(names), ["y"]
    assert w.main(*w.home_arg(), "--no-desktop") == 0
    assert saved_name(w) == saved
    before = w.name_asked
    w.answers = ["y"]
    assert w.main(*w.home_arg(), "--no-desktop") == 0
    assert w.name_asked == before and saved_name(w) == saved  # never asked again


def test_no_answer_and_no_terminal_leave_the_question_to_the_terminal_app(tmp_path):
    w = World(tmp_path)
    assert w.main("--yes", *w.home_arg()) == 0
    assert w.name_asked == 0 and saved_name(w) is None and "asks when it first opens" in w.text()


def test_the_name_option_answers_and_changes_it(tmp_path):
    w = World(tmp_path)
    assert w.main("--dry-run", *w.home_arg(), "--name", "Nova") == 0
    assert '"Nova md"' in w.text() and not w.private.exists()
    assert w.main("--yes", *w.home_arg(), "--name", "Nova") == 0 and saved_name(w) == "Nova"
    w.out.clear()
    assert w.main("--yes", *w.home_arg(), "--name", "Nova") == 0 and "call the apps" not in w.text()
    assert w.main("--yes", *w.home_arg()) == 0 and saved_name(w) == "Nova"
    assert w.main("--yes", *w.home_arg(), "--name", "iSaya") == 0 and saved_name(w) == ""  # the brand by name: PowerShell 5.1 drops an empty argument


def test_a_name_that_cannot_be_one_stops_before_anything_is_written(tmp_path):
    w = World(tmp_path)
    assert w.main("--yes", *w.home_arg(), "--name", "x" * 40) == 1
    assert "at most 24" in w.text() and "Nothing was changed" in w.text()
    assert w.device() is None and not w.private.exists() and w.run.writes() == []


# ---------- plugins ----------
def test_plugins_from_a_local_clone(tmp_path):
    w = World(tmp_path)
    folder = make_plugins(w.user)
    assert w.main("--yes", *w.home_arg(), "--plugins-from", str(folder)) == 0
    add = [c for c in w.run.writes() if c[2:4] == ["marketplace", "add"]]
    assert add[0][4] == str(folder)
    assert IDS <= w.run.installed


def test_plugins_from_uses_the_names_in_the_clone(tmp_path):
    w = World(tmp_path)
    folder = make_plugins(w.user, market="other-market", plugins=["a", "b"])
    assert w.main("--yes", *w.home_arg(), "--plugins-from", str(folder)) == 0
    assert {"a@other-market", "b@other-market"} <= w.run.installed


@pytest.mark.parametrize("bad", ["a&calc", "-x", "a b", "a|b", "ä", ""])
def test_a_plugin_name_that_could_reach_the_shell_is_refused(tmp_path, bad):
    w = World(tmp_path)
    folder = make_plugins(w.user, plugins=[bad])
    assert w.main("--yes", *w.home_arg(), "--plugins-from", str(folder)) == 1
    assert not any(c[1:3] == ["plugin", "install"] for c in w.run.writes())
    assert "may hold only letters" in w.text() or "cannot be read" in w.text()
    with pytest.raises(ValueError):
        S.tool_names(make_plugins(tmp_path / "second", market=bad or "x y"))


def test_broken_local_marketplace_is_a_problem(tmp_path):
    w = World(tmp_path)
    folder = make_plugins(w.user)
    (folder / ".claude-plugin" / "marketplace.json").write_text("{", encoding="utf-8")
    assert w.main("--yes", *w.home_arg(), "--plugins-from", str(folder)) == 1
    assert "cannot be read as a marketplace" in w.text()


def test_marketplace_of_the_same_name_from_elsewhere_is_left_alone(tmp_path):
    w = World(tmp_path, markets=[{"name": "isaya-plugins", "source": "github", "repo": "someone/isaya-plugins"}])
    assert w.main("--yes", *w.home_arg()) == 1
    assert not any(c[1] == "plugin" for c in w.run.writes())
    assert "someone/isaya-plugins" in w.text()
    assert w.terminal_calls()  # the rest still goes ahead


def test_the_same_marketplace_already_added_is_not_added_again(tmp_path):
    w = World(tmp_path, markets=GITHUB_MARKET, installed={"isaya-ember@isaya-plugins"})
    assert w.main("--yes", *w.home_arg()) == 0
    plugin_writes = [c for c in w.run.writes() if c[1] == "plugin"]
    assert [c[2:4] for c in plugin_writes] == [["install", "isaya-progress@isaya-plugins"],
                                               ["install", "isaya-appbuilder@isaya-plugins"]]


def test_no_claude_prints_the_commands_instead(tmp_path):
    w = World(tmp_path)
    w.dev.which = lambda n: None
    assert w.main("--yes", *w.home_arg()) == 1
    t = w.text()
    assert "Claude Code (claude) is not found" in t and "claude plugin install isaya-ember@isaya-plugins" in t
    assert "Git is not found" in t
    assert w.device() is not None  # the device's own steps still ran


def test_no_plugins_prints_the_commands(tmp_path):
    w = World(tmp_path)
    assert w.main("--yes", *w.home_arg(), "--no-plugins") == 0
    assert not any(c[1] == "plugin" for c in w.run.writes())
    t = w.text()
    assert "To run by hand" in t and "claude plugin marketplace add iSayaGen/iSaya-Plugins" in t


# ---------- dry run, vault, questions ----------
def test_dry_run_passes_dry_run_and_vault_and_writes_nothing(tmp_path):
    w = World(tmp_path, tty=True)
    vault = str(tmp_path / "vault-here")
    assert w.main("--dry-run", "--vault", vault) == 0
    assert w.terminal_calls() == [{"argv": ["install", "--vault", vault, "--dry-run"], "python": sys.executable}]
    assert [c for c in w.run.writes() if c[0] != sys.executable] == [] and w.asked == []
    assert w.device() is None and not (tmp_path / "vault-here").exists() and not w.private.exists()
    assert "not set yet: the plan shows" in w.text() and "nothing was changed" in w.text()


def test_vault_is_passed_to_the_real_install(tmp_path):
    w = World(tmp_path, markets=GITHUB_MARKET, installed=IDS)
    w.main("--yes", *w.home_arg(), "--vault", str(tmp_path / "v"))
    assert w.terminal_calls()[0]["argv"] == ["install", "--vault", str(tmp_path / "v")]


@pytest.mark.parametrize("answer, ran", [("n", False), ("", False), ("y", True)])
def test_terminal_question(tmp_path, answer, ran):
    w = World(tmp_path, tty=True, answers=[answer], markets=GITHUB_MARKET, installed=IDS)
    assert w.main(*w.home_arg()) == 0
    assert w.asked == ["Go ahead? [y/N]: "]
    assert bool(w.terminal_calls()) == ran
    assert (w.device() is not None) == ran


def test_venv_python_stops_without_a_terminal(tmp_path):
    w = World(tmp_path, venv=True)
    assert w.main("--yes", *w.home_arg()) == 1
    assert w.run.writes() == [] and "virtual environment" in w.text() and w.device() is None


def test_venv_python_needs_its_own_yes_at_a_terminal(tmp_path):
    w = World(tmp_path, tty=True, venv=True, answers=["n"])
    assert w.main("--yes", *w.home_arg()) == 0
    assert w.run.writes() == [] and "hooks anyway" in w.asked[0]


def test_upper_case_env_as_windows_gives_it(tmp_path):
    """A copy of os.environ on Windows has only upper-case keys: OneDrive, Program Files and the user folder must
    still be found."""
    w = World(tmp_path)
    w.dev.env = {k.upper(): v for k, v in w.dev.env.items()}
    assert S.browsers(w.dev.env)["Chrome"] is not None
    w.dev.env["ONEDRIVE"] = str(w.user)
    assert w.main("--yes", *w.home_arg()) == 1
    assert "under OneDrive" in w.text() and w.run.calls == []


# ---------- the Code folder ----------
def test_code_folder_from_the_option_may_be_higher_and_a_set_one_is_kept(tmp_path):
    w = World(tmp_path, markets=GITHUB_MARKET, installed=IDS)
    assert w.main("--yes", *w.home_arg(), "--code", str(w.user)) == 1  # the user folder itself: refused
    assert "user folder or a drive root" in w.text() and w.device() is None
    higher = w.user / "Code"
    assert w.main("--yes", *w.home_arg(), "--code", str(higher)) == 0
    assert w.device()["code_root"] == str(higher)
    w.out.clear()
    assert w.main("--yes", *w.home_arg(), "--code", str(tmp_path)) == 0  # never replaces a set value
    assert w.device()["code_root"] == str(higher)


@pytest.mark.parametrize("bad, why", [("rel\\x", "full path"), ("missing", "does not exist")])
def test_a_code_folder_that_cannot_be_used_stops_before_anything(tmp_path, bad, why):
    w = World(tmp_path, tty=True)
    value = bad if bad != "missing" else str(tmp_path / "nope")
    assert w.main("--code", value) == 1
    assert why in w.text() and w.asked == [] and w.device() is None and w.run.calls == []


def test_a_repo_outside_the_code_folder_is_a_note(tmp_path):
    w = World(tmp_path, markets=GITHUB_MARKET, installed=IDS)
    other = tmp_path / "Elsewhere"
    other.mkdir()
    assert w.main("--yes", *w.home_arg(), "--code", str(other)) == 0
    assert "is not inside the Code folder" in w.text() and w.device()["code_root"] == str(other)


def test_a_repo_right_inside_the_user_folder_suggests_no_code_folder(tmp_path):
    w = World(tmp_path, markets=GITHUB_MARKET, installed=IDS)
    w.dev.env["USERPROFILE"] = str(w.repo.parent)  # the repo's parent is the user folder
    assert w.main("--yes", *w.home_arg()) == 0
    assert "code_root" not in w.device() and "--code PATH" in w.text()


# ---------- shortcuts: real shortcut files, in folders of the test ----------
from isaya_core import shortcuts  # noqa: E402

NAMES = ["iSaya Terminal", "iSaya db", "iSaya md"]
ICONS = "Icons on the desktop too? [y/N]: "


def ready(tmp_path, **kw):
    """A device where only the shortcuts are missing: the folders are set and the plugins are there."""
    w = World(tmp_path, markets=GITHUB_MARKET, installed=IDS, **kw)
    for folder, _, script, _ in shortcuts.APPS:
        (w.repo / "Apps" / folder / script).write_text("", encoding="utf-8")
    return w


def names(folder):
    return sorted(f.stem for f in folder.iterdir())


def test_the_apps_go_into_the_start_menu_and_a_second_run_changes_nothing(tmp_path):
    w = ready(tmp_path)
    assert w.main("--yes", *w.home_arg()) == 0
    assert names(w.menus["start"]) == NAMES and names(w.menus["desktop"]) == []  # no terminal to ask: no icons on the desktop
    link = shortcuts.read(w.menus["start"] / "iSaya md.lnk")
    assert link.arguments == f'"{w.repo / "Apps" / "iSaya-md" / "run.py"}" --shortcut' and link.app_id == "iSayaGen.iSayaMd"
    before = {f: f.read_bytes() for f in w.menus["start"].iterdir()}
    w.out.clear()
    assert w.main("--yes", *w.home_arg()) == 0
    assert {f: f.read_bytes() for f in w.menus["start"].iterdir()} == before and "Start menu" not in w.text()


@pytest.mark.parametrize("answer, icons", [("", []), ("y", NAMES)])
def test_the_desktop_is_asked_before_the_plan(tmp_path, answer, icons):
    w = ready(tmp_path, tty=True, answers=[answer, "y"])
    assert w.main(*w.home_arg()) == 0
    assert w.asked == [ICONS, "Go ahead? [y/N]: "]
    assert names(w.menus["desktop"]) == icons and names(w.menus["start"]) == NAMES


def test_the_desktop_options_answer_the_question(tmp_path):
    w = ready(tmp_path, tty=True)
    assert w.main("--yes", "--no-desktop", *w.home_arg()) == 0 and names(w.menus["desktop"]) == []
    assert w.main("--yes", "--desktop") == 0 and names(w.menus["desktop"]) == NAMES
    assert w.main("--yes") == 0  # all there: not asked again
    assert w.asked == []
    with pytest.raises(SystemExit):
        w.main("--desktop", "--no-desktop")


def test_saying_no_to_the_plan_makes_no_shortcut(tmp_path):
    w = ready(tmp_path, tty=True, answers=["y", "n"])
    assert w.main(*w.home_arg()) == 0
    assert names(w.menus["start"]) == names(w.menus["desktop"]) == []


def test_the_dry_run_shows_them_and_writes_none(tmp_path):
    w = ready(tmp_path, tty=True)
    assert w.main("--dry-run", *w.home_arg()) == 0
    t = w.text()
    assert 'add "iSaya Terminal" to the Start menu' in t and "--desktop adds them" in t and "to the desktop" not in t
    assert names(w.menus["start"]) == [] and w.asked == []
    w.out.clear()
    assert w.main("--dry-run", "--desktop", *w.home_arg()) == 0
    assert 'add "iSaya db" to the desktop' in w.text() and names(w.menus["desktop"]) == []


def test_old_shortcuts_of_ours_are_repaired_and_get_no_twin(tmp_path):
    """Private shortcuts from before setup made them: in the Start menu, on the desktop and on the taskbar, with another icon."""
    w = ready(tmp_path)
    old = shortcuts.Link(sys.executable, '"C:\\old\\launch.py"', str(tmp_path), "C:\\old\\private.ico", "iSayaGen.iSayaTerminal")
    for folder in w.menus.values():
        shortcuts.write(folder / "iSaya Terminal.lnk", old)
    assert w.main("--yes", *w.home_arg()) == 0
    assert names(w.menus["start"]) == NAMES and names(w.menus["desktop"]) == names(w.menus["taskbar"]) == ["iSaya Terminal"]
    for folder in w.menus.values():
        assert str(w.repo) in shortcuts.read(folder / "iSaya Terminal.lnk").icon


def test_another_programs_shortcut_of_that_name_is_left_alone(tmp_path):
    w = ready(tmp_path)
    theirs = w.menus["start"] / "iSaya md.lnk"
    shortcuts.write(theirs, shortcuts.Link(sys.executable, "", str(tmp_path), "", "Someone.Else"))
    before = theirs.read_bytes()
    assert w.main("--yes", *w.home_arg()) == 0
    assert theirs.read_bytes() == before and "left alone" in w.text()
    assert w.main("--remove-shortcuts", "--yes") == 0
    assert names(w.menus["start"]) == ["iSaya md"] and theirs.read_bytes() == before


def test_remove_shortcuts_takes_only_ours_and_does_nothing_else(tmp_path):
    w = ready(tmp_path, tty=True, answers=["n", "y"])
    assert w.main("--yes", "--desktop", *w.home_arg()) == 0
    shortcuts.write(w.menus["taskbar"] / "iSaya db.lnk", shortcuts.read(w.menus["start"] / "iSaya db.lnk"))
    w.run.calls.clear()
    device = w.device()
    assert w.main("--remove-shortcuts", "--dry-run") == 0 and names(w.menus["start"]) == NAMES
    assert w.main("--remove-shortcuts") == 0 and names(w.menus["start"]) == NAMES  # answered no
    assert w.main("--remove-shortcuts") == 0
    assert names(w.menus["start"]) == names(w.menus["desktop"]) == [] and names(w.menus["taskbar"]) == ["iSaya db"]
    assert "Unpin" in w.text() and w.run.calls == [] and w.device() == device
    w.dev.tty = False
    assert w.main("--yes") == 0 and names(w.menus["start"]) == NAMES  # setup puts them back
    assert w.main("--remove-shortcuts") == 3 and names(w.menus["start"]) == NAMES


def test_without_a_lasting_python_there_are_no_shortcuts(tmp_path):
    w = ready(tmp_path)
    w.dev._lasting = lambda: (None, "this Python runs in a virtual environment (x)")
    assert w.main("--yes", *w.home_arg()) == 1
    assert names(w.menus["start"]) == [] and "no shortcuts" in w.text()


def test_inside_claude_code_setup_says_where_the_icons_may_be(tmp_path):
    w = ready(tmp_path)
    w.dev.env["CLAUDECODE"] = "1"
    assert w.main("--yes", *w.home_arg()) == 0
    assert "once more in a PowerShell window" in w.text()
