"""What a new person meets first: the quick look's four cards, and words that fit any agent (the page is not tied to one harness)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = [ROOT / "index.html", *sorted((ROOT / "static").glob("*.js"))]


def code(f):
    """The file without whole-line comments: what a person can see is in the rest."""
    return "\n".join(line for line in f.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith(("//", "/*")))


def test_the_page_speaks_of_an_agent_not_of_claude():
    """Claude is named only where it is a fact: its own sidebar and folders, and Claude Code as an example or for /note."""
    for f in PAGE:
        text = re.sub(r"Claude Code|Claude's sidebar|Claude sidebar|claude-code|\.claude\b|// .*", "", code(f))
        assert not re.search(r"claude", text, re.I), f"{f.name}: {re.search(r'.{0,60}claude.{0,40}', text, re.I)[0]}"


def test_the_quick_look_has_four_cards_and_starts_after_the_name():
    board = (ROOT / "static" / "7-board.js").read_text(encoding="utf-8")
    cards = board.split("const TOUR = [", 1)[1].split("\n];", 1)[0]
    assert len(re.findall(r"^  \{t: .*?, at: \(\) => \$\(", cards, re.M)) == 4  # each with the part it outlines
    assert "if (first && !tourSeen()) openTour();" in board and "else if (!tourSeen()) openTour();" in board
    assert "openTour()" in (ROOT / "static" / "5-ui.js").read_text(encoding="utf-8")  # the ⓘ button shows it again
