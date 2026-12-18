"""iSaya-md's comments in .md previews: read only, through isaya_core.comments.Reader (decision 0014). Temp data folders only.

The checks: no comments, all done, one needs you, a comment that cannot be placed, many comments, iSaya-md missing; and that a
read never creates, renames or writes anything in the data folder, also with a broken or newer comments.json."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from isaya_terminal import paths
import server
from isaya_core import comments

REPO = Path(__file__).resolve().parent.parent
PID, OTHER_PID = "a" * 16, "b" * 16
LONG = "This paragraph has enough words in it to be found again, and nothing else in the world reads quite like it."
DOC = f"# Title\n\n{LONG}\n\n## Notes\n\nA second paragraph with words of its own.\n"


@pytest.fixture
def md(tmp_path, monkeypatch):
    """A data folder, an iSaya root, one listed .md file (preview id PID) and a store writer for the test's own data."""
    data = tmp_path / "Data"
    data.mkdir()
    monkeypatch.setenv("ISAYA_DATA", str(data))
    monkeypatch.setenv("ISAYA_ROOT", str(tmp_path))
    monkeypatch.setattr(server, "MD_COMMENTS", comments.Reader())  # a fresh cache per test
    doc = tmp_path / "Proj" / "Doc.md"
    doc.parent.mkdir()
    doc.write_text(DOC, encoding="utf-8")
    other = tmp_path / "Proj" / "Other.md"
    other.write_text("# Other\n", encoding="utf-8")
    listed = {PID: str(doc), OTHER_PID: str(other)}
    monkeypatch.setattr(server, "listed_md", lambda: dict(listed))
    monkeypatch.setattr(server, "preview_path", lambda pid: Path(listed[pid]) if pid in listed else None)
    monkeypatch.setattr(server, "viewable", lambda p: True)
    return data, doc, comments.Comments(data)


def pin(store, doc, text="note", state=None, block=LONG, pos=1):
    p = store.add(str(doc), text, block, pos, "Title", "paragraph")
    if state:
        store.set_state(p["id"], state, reason="Which one?" if state == "needs" else None)
    return p


def listing(folder):
    return sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in folder.iterdir())


def test_no_comments(md):
    data, _, _ = md
    assert server.md_counts() == {} and server.md_comments_of(PID) == {"pins": [], "why": ""}
    assert list(data.iterdir()) == []  # nothing was made


def test_all_done_counts_nothing_but_still_shows(md):
    _, doc, store = md
    pin(store, doc, state="done")
    assert server.md_counts() == {}
    assert [p["state"] for p in server.md_comments_of(PID)["pins"]] == ["done"]


def test_one_needs_you_and_many(md):
    _, doc, store = md
    pin(store, doc, state="needs")
    for n in range(12):
        pin(store, doc, text=f"note {n}", state=("sent", "review", None)[n % 3])
    assert server.md_counts() == {PID: {"n": 13, "needs": 1}}
    got = server.md_comments_of(PID)["pins"]
    assert len(got) == 13 and got[0]["reason"] == "Which one?"
    assert all(set(p) <= {"id", "text", "state", "el", "ts", "anchor", "report", "reason"} for p in got)  # no before/auto
    assert server.md_comments_of(OTHER_PID)["pins"] == []


def test_a_comment_that_cannot_be_placed_is_still_sent(md):
    """The page places comments; the server sends every comment of the file, also one whose block is gone."""
    _, doc, store = md
    pin(store, doc, block="A paragraph that is not in the file any more, with enough words to be one.", pos=7)
    assert len(server.md_comments_of(PID)["pins"]) == 1


def test_a_file_that_is_not_listed_or_not_md_is_404(md, monkeypatch):
    assert server.md_comments_of("c" * 16) is None and server.md_comments_of("nonsense") is None
    monkeypatch.setattr(server, "viewable", lambda p: False)
    assert server.md_comments_of(PID) is None


def test_comments_show_when_isaya_md_is_missing(md, monkeypatch, tmp_path):
    _, doc, store = md
    pin(store, doc)
    monkeypatch.setenv("ISAYA_MD_REPO", str(tmp_path / "no-isaya-md"))
    assert [a["found"] for a in server.app_list() if a["id"] == "isaya-md"] == [False]
    assert server.md_counts() == {PID: {"n": 1, "needs": 0}} and len(server.md_comments_of(PID)["pins"]) == 1


@pytest.mark.parametrize("bad", [None, b"{broken", b'{"v": 9, "files": {}}', b'{"v": 1, "files": {}}'])
def test_a_read_never_changes_the_data_folder(md, bad):
    data, doc, store = md
    pin(store, doc)
    (data / comments.LOCK_NAME).unlink()  # the writer's lock: a read must not make it again
    if bad is not None:
        (data / comments.NAME).write_bytes(bad)
    before = listing(data)
    server.md_counts()
    got = server.md_comments_of(PID)
    assert listing(data) == before
    assert (got["pins"] != []) == (bad is None) and (bool(got["why"]) == (bad is not None))


def test_a_live_pins_json_shows_nothing_and_says_migrate(md):
    data, doc, store = md
    pin(store, doc)
    (data / "pins.json").write_text('{"v": 1, "files": {}, "trash": [], "aside": []}', encoding="utf-8")
    got = server.md_comments_of(PID)
    assert got["pins"] == [] and "python -m isaya_core migrate" in got["why"]


def test_the_resolved_spelling_of_a_listed_path_finds_its_comments(md, monkeypatch):
    _, doc, store = md
    pin(store, doc)
    monkeypatch.setattr(server, "listed_md", lambda: {PID: str(doc).upper()})
    assert server.md_counts() == {PID: {"n": 1, "needs": 0}}


def test_the_terminal_never_writes_comments():
    for f in [*REPO.glob("*.py"), *(REPO / "isaya_terminal").glob("*.py"), *(REPO / "static").glob("*.js")]:
        text = f.read_text(encoding="utf-8")
        for bad in ("comments.Comments(", "comments.migrate", "notes.convert", "import isaya_md", "from isaya_md", ".answer(", "/api/pin"):
            assert bad not in text, (f.name, bad)


# ---------- the page module's pure parts, in node, on the core's real bundle ----------
NODE = shutil.which("node")


def test_the_page_module_places_comments_like_isaya_md():
    if NODE is None:
        if os.environ.get("ISAYA_NEED_NODE"):
            pytest.fail("node is not installed")
        pytest.skip("node is not installed")
    web = Path(paths.CORE.__file__).resolve().parent / "web"
    env = {**os.environ, "ISAYA_CORE_WEB": str(web)}
    done = subprocess.run([NODE, "--test", str(REPO / "tests" / "js" / "md-comments.test.mjs")], capture_output=True, text=True,
                          encoding="utf-8", timeout=120, cwd=str(REPO), env=env)
    assert done.returncode == 0, done.stdout + done.stderr
