"""Other folders: files outside every project are found through the Terminal's log and the agent's own setup, and nothing beside them."""
import json

import pytest

from conftest import write
from isaya_md import access, elsewhere


class Ctx:
    def __init__(self, world, monkeypatch):
        self.world = world
        self.home = world.base / "person"
        self.claude, self.data = self.home / ".claude", world.base / "terminal-data"
        self.claude.mkdir(parents=True)
        self.data.mkdir()
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(self.claude))
        monkeypatch.setenv("ISAYA_HOME", str(self.data))
        monkeypatch.setenv("USERPROFILE", str(self.home))
        self.seen = []

    def agent_wrote(self, path, text="# T\n", archived=False):
        write(path, text)
        self.seen.append(path)
        log = self.data / ("events-archive/2026-11.jsonl" if archived else "events.jsonl")
        log.parent.mkdir(exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "edit", "file": str(path), "ts": 5.0, "session": "s", "cwd": "C:\\x"}) + "\n")
        (self.data / "events.jsonl").touch()
        return path

    def rows(self, app=None):
        return {(f["project"], f["rel"]) for f in (app or self.world.app()).index.current().files if f["section"] == "other"}


@pytest.fixture
def c(world, monkeypatch):
    assert "appdata" in elsewhere.PASSED
    monkeypatch.setattr(elsewhere, "PASSED", {"approaming"})  # the tests' own temp folder lies in AppData
    return Ctx(world, monkeypatch)


def test_a_repo_is_shown_whole_any_other_folder_only_by_its_file(c):
    (c.home / "profile" / ".git").mkdir(parents=True)
    c.agent_wrote(c.home / "profile" / "AGENTS.md", archived=True)
    write(c.home / "profile" / "rules" / "git.md")
    c.agent_wrote(c.home / "Documents" / "letter.md")
    write(c.home / "Documents" / "private.md")
    app = c.world.app()
    assert c.rows(app) == {("profile", "AGENTS.md"), ("profile", "rules/git.md"), ("Documents", "letter.md")}
    assert access.check(app.index, str(c.home / "Documents" / "letter.md"))
    with pytest.raises(access.Refused):
        access.check(app.index, str(c.home / "Documents" / "private.md"))
    write(c.home / "Documents" / "photo.png", b"\x89PNG")
    with pytest.raises(access.Refused):
        access.check_asset(app.index, str(c.home / "Documents" / "photo.png"), 1000)


def test_what_never_shows(c, monkeypatch, terminal):
    vault = c.world.vault
    for path in (c.home / "AppRoaming" / "x" / "a.md", c.home / ".hidden" / "a.md", c.claude / "projects" / "p" / "memory" / "m.md", c.data / "a.md",
                 vault / "a.md", c.home / "node_modules" / "a.md"):
        c.agent_wrote(path)
    gone = c.agent_wrote(c.home / "gone.md")
    gone.unlink()
    c.agent_wrote(c.world.alpha / "in-a-project.md")  # listed with its project
    temp = c.world.base / "temp"
    monkeypatch.setattr(terminal.core.places, "temp_roots", lambda: (temp,))
    c.agent_wrote(temp / "t.md")
    assert c.rows() == set()


def test_the_agents_setup_files(c):
    write(c.claude / "CLAUDE.md", "# Rules\n@~/profile/AGENTS.md\nBe short.\n")
    write(c.claude / "skills" / "note" / "SKILL.md")
    write(c.claude / "other.md")
    (c.home / "profile" / ".git").mkdir(parents=True)
    write(c.home / "profile" / "AGENTS.md")
    app = c.world.app()
    assert c.rows(app) == {("Agent setup", "CLAUDE.md"), ("Agent setup", "skills/note/SKILL.md"), ("profile", "AGENTS.md")}
    with pytest.raises(access.Refused):
        access.check(app.index, str(c.claude / "other.md"))


def test_a_setup_file_can_be_read_and_saved(c, serve):
    file = write(c.claude / "CLAUDE.md", "# Rules\nBe short.\n")
    app = c.world.app()
    client = serve(app)
    from urllib.parse import quote
    code, got = client.get_json("/api/file?path=" + quote(str(file)))
    assert code == 200 and "Be short." in got["text"]
    r, data = client.save({"path": str(file), "text": "# Rules\nBe brief.\n", "base_hash": got["hash"]})
    assert r.status == 200, data
    assert file.read_text(encoding="utf-8") == "# Rules\nBe brief.\n"


def test_two_folders_of_one_name_are_told_apart(c):
    c.agent_wrote(c.home / "a" / "notes" / "x.md")
    c.agent_wrote(c.home / "b" / "notes" / "x.md")
    assert {p for p, _ in c.rows()} == {"notes (a)", "notes (b)"}


def test_other_folders_are_no_projects(c):
    from isaya_md import handoff, newfile
    c.agent_wrote(c.home / "Documents" / "letter.md")
    app = c.world.app()
    snap = app.index.current()
    assert "Documents" not in {i["label"] for i in newfile.ideas(app.settings, snap)}
    row = next(f for f in snap.files if f["name"] == "letter.md")
    assert "belongs to no project" in handoff.place(app, snap, row).why
