"""Checks for providers (providers.py, adapters/claude_code/provider.py): the server asks the harness for skills,
mods, usage and names only through a provider, and works with NullProvider (no harness) too.
The Claude Code provider is tested on a fake ~/.claude folder; the real one is never written."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "adapters" / "claude_code"))
from isaya_terminal import providers  # noqa: E402
import provider as claude_provider  # noqa: E402
import server  # noqa: E402


def test_frontmatter_reads_name_and_description(tmp_path):
    f = tmp_path / "SKILL.md"
    f.write_text('---\nname: note\ndescription: "Park an idea"\n---\nbody', encoding="utf-8")
    assert claude_provider.frontmatter(f) == {"name": "note", "description": "Park an idea"}


def test_load_picks_the_harness():
    assert isinstance(providers.load(str, env={"ISAYA_HARNESS": "none"}), providers.NullProvider)
    assert providers.load(str, env={"ISAYA_HARNESS": "claude-code"}).name == "claude-code"
    with pytest.raises(ValueError):
        providers.load(str, env={"ISAYA_HARNESS": "nope"})


def test_every_provider_has_the_same_methods():
    methods = {m for m in dir(providers.NullProvider) if not m.startswith("_")}
    assert methods <= set(dir(claude_provider.ClaudeCodeProvider))


# ---------- Claude Code provider on a fake ~/.claude ----------
@pytest.fixture
def claude(tmp_path):
    c = tmp_path / ".claude"
    (c / "skills" / "note").mkdir(parents=True)
    (c / "skills" / "note" / "SKILL.md").write_text("---\nname: note\ndescription: Park an idea\n---\n", encoding="utf-8")
    mod = tmp_path / "mods" / "skins"
    (mod / "skills" / "skin-designer").mkdir(parents=True)
    (mod / "skills" / "skin-designer" / "SKILL.md").write_text("---\nname: skin-designer\n---\n", encoding="utf-8")
    (c / "plugins").mkdir()
    (c / "plugins" / "installed_plugins.json").write_text(json.dumps(
        {"plugins": {"skins@kit": [{"installPath": str(mod), "version": "1.0"}]}}), encoding="utf-8")
    (c / "settings.json").write_text(json.dumps({"enabledPlugins": {"skins@kit": False}, "outputStyle": "x"}), encoding="utf-8")
    proj = c / "projects" / "C--work-demo-app"
    (proj / "memory").mkdir(parents=True)
    (proj / "memory" / "taste.md").write_text("---\nname: taste\ndescription: calm motion\n---\n", encoding="utf-8")
    (proj / "s-1.jsonl").write_text(json.dumps({"cwd": r"C:\work\demo-app"}) + "\n"
                                    + json.dumps({"type": "custom-title", "customTitle": "Zen landing page"}) + "\n", encoding="utf-8")
    return c


def test_catalog_reads_skills_and_mods(claude):
    helper = claude / "skills" / "isaya-cheatsheet"
    helper.mkdir()
    (helper / "SKILL.md").write_text("---\nname: isaya-cheatsheet\n---\n", encoding="utf-8")
    prov = claude_provider.ClaudeCodeProvider(claude, lambda cwd: Path(cwd).name)
    cat = prov.catalog()
    assert [s["name"] for s in cat["skills"]] == ["note"]  # no skill of a switched-off mod, nor iSaya's own helper
    assert cat["mods"][0]["skills"] == ["skin-designer"]  # the Mods panel still names them
    assert cat["mods"][0]["id"] == "skins@kit" and cat["mods"][0]["enabled"] is False
    assert "projects" not in cat and "memories" not in cat  # those come from folders(), rolled up by the core
    assert cat["model_style"] == "x"
    (claude / "settings.json").write_text(json.dumps({"enabledPlugins": {"skins@kit": True}}), encoding="utf-8")
    assert {s["name"] for s in prov.catalog()["skills"]} == {"note", "skin-designer"}


def test_folders_are_raw_rows(claude):
    rows = claude_provider.ClaudeCodeProvider(claude, str).folders()
    assert len(rows) == 1 and rows[0]["key"] == "C--work-demo-app"
    assert [(s["id"], s["cwd"]) for s in rows[0]["sessions"]] == [("s-1", r"C:\work\demo-app")]
    assert rows[0]["memories"] == [{"name": "taste", "desc": "calm motion"}]  # no project name: the core decides


def test_titles_come_from_the_transcripts(claude):
    assert claude_provider.ClaudeCodeProvider(claude, str).titles() == {"s-1": "Zen landing page"}


def test_mods_switch_through_settings(claude):
    p = claude_provider.ClaudeCodeProvider(claude, str)
    assert p.mod_state("skins@kit") is False and p.mod_state("unknown@x") is None
    done, msg = p.apply_mods({"skins@kit": True})
    assert done and "skins on" in msg
    data = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
    assert data == {"enabledPlugins": {"skins@kit": True}, "outputStyle": "x"}  # nothing else changed
    assert (claude / "settings.json.isaya-install-bak-last").exists()  # the installer's writer and backups
    assert not (claude / "settings.json.isaya-tmp").exists()


# ---------- the server with no harness at all ----------
@pytest.fixture
def no_harness(monkeypatch):
    monkeypatch.setattr(server, "PROVIDER", providers.NullProvider())
    monkeypatch.setattr(server, "_vault_cache", (0.0, None))
    yield
    server._vault_cache = (0.0, None)


def test_vault_without_a_harness_uses_projects_from_events(no_harness, monkeypatch):
    evs = [{"session": "a", "cwd": r"C:\work\demo", "kind": "edit", "ts": 5, "file": r"C:\work\demo\x.html"},
           {"session": "b", "cwd": r"C:\work\demo", "kind": "prompt", "ts": 9}]
    monkeypatch.setattr(server, "all_events", lambda: evs)
    monkeypatch.setattr(server, "file_exists", lambda p: True)
    v = server.scan_vault()
    assert v["harness"] == "none" and v["caps"] == [] and v["skills"] == [] and v["mods"] == []
    assert v["projects"] == [{"id": "folder:demo", "name": "demo", "path": r"C:\work\demo", "paths": [r"C:\work\demo"],
                              "sessions": 2, "memories": 0, "last": 9}]
    assert v["scratch"] == {"sessions": 0, "memories": 0, "last": 0}
    assert v["files"][0]["project"] == "demo"


def test_disk_measure_finishes(no_harness):
    server._disk.update(busy=True, items=[])
    server._measure_disk()  # it once crashed silently and left the Disk window "measuring" forever
    assert server._disk["busy"] is False and {i["name"] for i in server._disk["items"]} >= {"Event log", "Thumbnail maker"}


def test_groups_come_from_the_sidebar_and_are_cached(claude, tmp_path):
    app = tmp_path / "app"
    (app / "claude-code-sessions" / "a" / "o").mkdir(parents=True)
    (app / "claude-code-sessions" / "a" / "o" / "local_x.json").write_text(json.dumps({"cliSessionId": "s-1"}), encoding="utf-8")
    cfg = app / "claude_desktop_config.json"
    cfg.write_text(json.dumps({"preferences": {"epitaxyPrefs": {"dframe-group-scopes": {"a/o": {
        "groups": [{"id": "cg-1", "name": "Customize Claude"}], "assignments": {"code:local_x": "cg-1"}}}}}}), encoding="utf-8")
    p = claude_provider.ClaudeCodeProvider(claude, str, None, app)
    assert "groups" in p.capabilities
    assert p.groups() == {"s-1": "Customize Claude"}
    cfg.write_text("{broken", encoding="utf-8")
    assert p.groups() == {"s-1": "Customize Claude"}  # still the cached answer inside 10 s
    p._groups = (0.0, {})
    assert p.groups() == {}
    assert claude_provider.ClaudeCodeProvider(claude, str).groups() == {}  # no app folder
    assert providers.NullProvider().groups() == {}
