"""setupfiles.py: the files Claude Code takes its instructions from, followed as far as Claude Code follows them."""
from isaya_core.adapters.claude_code import setupfiles


def put(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_claude_md_what_it_takes_in_and_the_rest(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    claude = tmp_path / ".claude"
    main = put(claude / "CLAUDE.md", "@~/shared/AGENTS.md\nSee @notes.md and `@no.md`, mail me@x.md\n```\n@nor-this.md\n```\n")
    notes, shared, more = put(claude / "notes.md"), put(tmp_path / "shared" / "AGENTS.md", "@more.md @AGENTS.md"), put(tmp_path / "shared" / "more.md")
    for other in ("no.md", "nor-this.md", "x.md", "projects/p/memory/m.md"):
        put(claude / other)
    own = [put(claude / p) for p in ("rules/a/b.md", "agents/c.md", "commands/d.md", "skills/e/SKILL.md")]
    put(claude / "skills" / "e" / "extra.md")
    assert setupfiles.files(claude) == {main: True, notes: True, shared: False, more: False, **dict.fromkeys(own, True)}


def test_nothing_there(tmp_path):
    assert setupfiles.files(None) == {} == setupfiles.files(tmp_path / "none")
