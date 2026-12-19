"""+ New: the offers, making files from templates, and parking an idea. Temp data only."""
import json

import pytest

from conftest import write
from isaya_md import newfile

JSON_HEAD = {"Content-Type": "application/json"}


class Ctx:
    def __init__(self, world, serve, monkeypatch, terminal):
        self.world, self.terminal, self.serve = world, terminal, serve
        world.library.rmdir()  # the Library folder of this PC does not exist yet
        self.later = world.base / "isaya-data" / "later.json"  # the Later notes live in the core's shared data folder
        self.later.parent.mkdir()
        (world.base / "terminal-data").mkdir()  # the Terminal's data folder: no old later.json in it
        monkeypatch.setenv("ISAYA_DATA", str(self.later.parent))
        monkeypatch.setenv("ISAYA_HOME", str(world.base / "terminal-data"))
        world.write_registry()  # into the data folder set above
        from isaya_core import notes
        self.notes = notes
        world.configure(cross_project_workspace="shared-ws")
        self.app = world.app()
        self.client = serve(self.app)

    def post(self, route, body, **kw):
        r, data = self.client.request("POST", route, body=json.dumps(body).encode(), headers=JSON_HEAD, **kw)
        return r.status, json.loads(data)

    def offers(self):
        code, out = self.client.get_json("/api/new")
        assert code == 200
        return out

    def home(self, kind=None, label=None):
        return next(h for h in self.offers()["homes"] if (kind is None or h["kind"] == kind) and (label is None or h["label"] == label))

    def new(self, template, title, home):
        return self.post("/api/new", {"template": template, "title": title, "home": home})


@pytest.fixture
def c(world, serve, monkeypatch, terminal):
    return Ctx(world, serve, monkeypatch, terminal)


def test_the_offers(c):
    out = c.offers()
    assert [t["name"] for t in out["templates"]] == ["idea", "note", "post", "adr", "plan"]
    kinds = {h["kind"] for h in out["homes"]}
    assert kinds == {"library", "workbench", "adr"}
    assert c.home("library")["state"] == "missing" and c.home("workbench")["state"] == "ok"
    assert {h["label"] for h in out["homes"] if h["kind"] == "adr"} == {"alpha", "beta"}
    assert [i["key"] for i in out["ideas"]][-2:] == ["cross", "general"]
    assert {i["label"] for i in out["ideas"]} >= {"alpha", "beta", "General (no project)"}
    assert out["terminal"] is True


def test_without_a_cross_project_workspace_the_idea_menu_has_no_such_group(c):
    c.world.configure()  # nothing set
    from isaya_md import settings
    c.app.settings = settings.load()
    c.app.index.settings = c.app.settings
    keys = [i["key"] for i in c.offers()["ideas"]]
    assert "cross" not in keys and keys[-1] == "general"
    assert c.post("/api/idea", {"text": "x", "project": "cross"})[0] == 400


def test_a_learning_note_goes_to_knowledge_and_the_folder_is_made_on_create(c):
    assert not c.world.library.exists()
    code, out = c.new("note", "What I learned about Flask", "library")
    assert code == 200 and out["listed"] is True and out["name"] == "what-i-learned-about-flask.md"
    text = (c.world.library / out["name"]).read_text(encoding="utf-8")
    assert text.startswith("---\nkind: note\n") and "status: draft" in text and "# What I learned about Flask\n" in text
    listed = {f["id"]: f for f in c.client.get_json("/api/files")[1]["files"]}
    assert listed[out["id"]]["source"] == "library" and listed[out["id"]]["props"]["status"] == "draft"
    assert c.home("library")["state"] == "ok"  # the Tree picks the source up without a restart


def test_every_template_lands_where_the_note_says(c):
    c.world.library.mkdir()
    for template, home, folder in (("note", "library", c.world.library), ("post", "library", c.world.library), ("plan", "workbench", c.world.workbench)):
        code, out = c.new(template, f"A {template}", home)
        assert code == 200 and (folder / out["name"]).is_file()
        assert f"kind: {template}" in (folder / out["name"]).read_text(encoding="utf-8")
    alpha = c.home("adr", "alpha")
    code, out = c.new("adr", "Use plain files", alpha["key"])
    made = c.world.alpha / "docs" / "decisions" / "0001-use-plain-files.md"
    assert code == 200 and made.is_file()
    text = made.read_text(encoding="utf-8")
    assert text.startswith("# 0001: Use plain files\n\nStatus: proposed\nDate: ") and "---" not in text  # the shape of every decision record
    beta = c.home("adr", "beta")  # the repo: decisions live next to the code
    assert c.new("adr", "Two", beta["key"])[0] == 200 and (c.world.beta / "docs" / "decisions" / "0001-two.md").is_file()


def test_decision_numbers_continue_the_folder(c):
    folder = c.world.beta / "docs" / "decisions"
    write(folder / "0001-a.md", "# 1\n")
    write(folder / "0007-b.md", "# 7\n")
    write(folder / "notes.md", "x")
    assert c.new("adr", "Next one", c.home("adr", "beta")["key"])[0] == 200
    assert (folder / "0008-next-one.md").is_file()
    assert "number 0009" in c.home("adr", "beta")["line"]


def test_a_title_clash_adds_a_number_and_never_overwrites(c):
    c.world.library.mkdir()
    mine = write(c.world.library / "same.md", "MINE\n")
    code, out = c.new("note", "Same", "library")
    assert code == 200 and out["name"] == "same-2.md" and mine.read_text(encoding="utf-8") == "MINE\n"
    assert c.new("note", "Same", "library")[1]["name"] == "same-3.md"


@pytest.mark.parametrize("title, name", [
    ("..\\x", "x.md"), ("../../etc/passwd", "etc-passwd.md"), ("CON", "con-file.md"), ("nul.txt", "nul-txt.md"), ("COM1", "com1-file.md"),
    ("   trailing dots...  ", "trailing-dots.md"), ("Ünïcode Tïtle", "unicode-title.md"), ("???", "note.md"), ("a" * 500, "a" * 60 + ".md"),
    ("line\nbreak\tand\x00nul", "line-break-and-nul.md"),
])
def test_hostile_titles_become_safe_names(c, title, name):
    c.world.library.mkdir()
    code, out = c.new("note", title, "library")
    assert code == 200 and out["name"] == name
    assert sorted(p.name for p in c.world.library.iterdir()) == [name]  # nothing outside the folder, nothing else
    assert not (c.world.base / "x.md").exists() and not (c.world.base / "passwd.md").exists()


def test_the_h1_is_one_clean_line(c):
    c.world.library.mkdir()
    out = c.new("note", "two\nlines\x07 here", "library")[1]
    assert "# two lines here\n" in (c.world.library / out["name"]).read_text(encoding="utf-8")


def test_a_title_is_needed_and_must_be_text(c):
    c.world.library.mkdir()
    for title in ("", "   ", "\n\t", None, 5):
        assert c.post("/api/new", {"template": "note", "title": title, "home": "library"})[0] == 400
    assert list(c.world.library.iterdir()) == []


def test_only_homes_the_server_offered_are_accepted(c):
    c.world.library.mkdir()
    outside = str(c.world.outside)
    for home in (outside, str(c.world.library), "..", "adr-0000000000000000", "", "workbench-not", "idea"):
        assert c.new("note", "x", home)[0] == 400, home
    assert c.new("note", "x", "workbench")[0] == 400  # a home of another kind
    assert c.new("plan", "x", "library")[0] == 400
    assert c.new("note", "x", c.home("adr", "beta")["key"])[0] == 400
    assert c.new("idea", "x", "library")[0] == 400 and c.new("nope", "x", "library")[0] == 400
    assert c.post("/api/new", {"template": "note", "title": "x"})[0] == 400
    assert list(c.world.outside.iterdir()) == [] and list(c.world.library.iterdir()) == []


def test_an_unset_source_offers_no_create(world, serve, monkeypatch, terminal):
    world.configure(library="")
    ctx = Ctx.__new__(Ctx)
    ctx.world, ctx.client, ctx.app = world, serve(world.app()), None
    out = ctx.client.get_json("/api/new")[1]
    home = next(h for h in out["homes"] if h["kind"] == "library")
    assert home["state"] == "unset" and "local.json" in home["line"]
    code, body = (lambda r: (r[0].status, json.loads(r[1])))(ctx.client.request("POST", "/api/new", body=json.dumps({"template": "note", "title": "x", "home": "library"}).encode(), headers=JSON_HEAD))
    assert code == 422 and body["error"] == "unavailable"


def test_a_knowledge_folder_whose_parent_is_missing_is_not_made(world, serve, terminal):
    world.configure(library=str(world.base / "no" / "such" / "Library"))
    client = serve(world.app())
    home = next(h for h in client.get_json("/api/new")[1]["homes"] if h["kind"] == "library")
    assert home["state"] == "noparent"
    r, _ = client.request("POST", "/api/new", body=json.dumps({"template": "note", "title": "x", "home": "library"}).encode(), headers=JSON_HEAD)
    assert r.status == 422 and not (world.base / "no").exists()


def test_a_folder_the_walk_refuses_is_taken_back(c, world, monkeypatch):
    monkeypatch.setattr(c.terminal.core.walk, "walkable", lambda r, h, f: False)  # the safety rules say no to this folder
    code, out = c.new("note", "x", "library")
    assert code == 422 and not world.library.exists()


def test_a_new_file_outside_the_list_is_still_refused_elsewhere(c):
    c.world.library.mkdir()
    stray = write(c.world.outside / "s.md", "x\n")
    r, _ = c.client.request("POST", "/api/visit", body=json.dumps({"path": str(stray)}).encode(), headers=JSON_HEAD)
    assert r.status == 403
    made = c.new("note", "Fine", "library")[1]
    r, _ = c.client.request("POST", "/api/visit", body=json.dumps({"path": str(c.world.library / made["name"])}).encode(), headers=JSON_HEAD)
    assert r.status == 200


def test_new_needs_the_token(c):
    r, _ = c.client.request("POST", "/api/new", body=b"{}", headers=JSON_HEAD, token=False)
    assert r.status == 403
    assert c.client.get("/api/new", token=False)[0].status == 403
    r, _ = c.client.request("POST", "/api/idea", body=b"{}", headers=JSON_HEAD, token=False)
    assert r.status == 403


# ---- ideas

def later_items():
    """The Later notes as the core hands them out (projects as local paths; the file holds neutral keys)."""
    from isaya_core import notes
    return notes.later_list()


def test_an_idea_goes_to_the_later_inbox_with_the_project_folder(c):
    ideas = {i["label"]: i["key"] for i in c.offers()["ideas"]}
    code, out = c.post("/api/idea", {"text": "  try   the\nthing  ", "project": ideas["alpha"]})
    assert code == 200 and out == {"ok": True}
    items = later_items()
    assert items[0]["text"] == "try the thing" and items[0]["project"] == str(c.world.alpha)
    c.post("/api/idea", {"text": "eco", "project": "cross"})
    c.post("/api/idea", {"text": "none", "project": "general"})
    items = later_items()
    assert items[1]["project"].endswith("shared-ws") and items[2]["project"] == ""


def test_an_idea_for_a_group_that_was_not_offered_is_refused(c):
    for project in (str(c.world.alpha), "..", "", "proj:alpha"):
        assert c.post("/api/idea", {"text": "x", "project": project})[0] == 400
    assert not c.later.exists()
    assert c.post("/api/idea", {"text": "   ", "project": "general"})[0] == 400
    assert c.post("/api/idea", {"text": "x" * 5000, "project": "general"})[0] == 413
    assert c.post("/api/idea", {"project": "general"})[0] == 400


def test_an_idea_is_parked_without_the_terminal_too(c, monkeypatch):
    c.world.configure(terminal=str(c.world.base / "nothing"))
    monkeypatch.delenv("ISAYA_TERMINAL")
    client = c.serve(c.world.app())
    r, data = client.request("POST", "/api/idea", body=json.dumps({"text": "x", "project": "general"}).encode(), headers=JSON_HEAD)
    assert r.status == 200 and json.loads(data) == {"ok": True}
    assert [i["text"] for i in later_items()] == ["x"]
    assert client.get_json("/api/new")[1]["terminal"] is False


def test_a_failed_write_is_reported(c, monkeypatch):
    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(c.notes, "later_add", boom)
    code, out = c.post("/api/idea", {"text": "x", "project": "general"})
    assert code == 500 and out["error"] == "write_failed" and "OSError" in out["reason"]


def test_a_save_that_did_not_reach_the_file_is_reported(c, monkeypatch):
    monkeypatch.setattr(c.notes, "later_add", lambda text, project="": {"id": "1", "text": text})  # returns an item, saves nothing
    code, out = c.post("/api/idea", {"text": "x", "project": "general"})
    assert code == 500 and "could not be written" in out["reason"]


def test_slug_and_title_helpers():
    assert newfile.slug("Hello, World!") == "hello-world"
    assert newfile.slug("") == "untitled" and newfile.slug("---") == "untitled"
    assert newfile.slug("lpt9") == "lpt9-file" and newfile.slug("Aux.md") == "aux-md"
    assert len(newfile.slug("word " * 100)) <= newfile.SLUG_MAX and not newfile.slug("word " * 100).endswith("-")
    assert newfile.clean_title("a‮b\x00c") == "a b c"
    assert newfile.next_number("/no/such/folder") == "0001"


def test_templates_have_properties_and_no_personal_data():
    for name in ("note", "post", "plan"):
        text = newfile.template_text(name)
        assert text.startswith("---\n") and "status: draft" in text and "{{title}}" in text and "\r" not in text
    assert "{{number}}" in newfile.template_text("adr") and "\r" not in newfile.template_text("adr")
    assert newfile.template_text("idea") is None and newfile.template_text("../x") is None


def test_a_title_cannot_fill_in_the_template():
    assert newfile.render("# {{title}}\n{{number}}\n", "See {{number}} and {{date}}", "0003") == "# See {{number}} and {{date}}\n0003\n"


def test_an_idea_the_inbox_would_cut_is_refused_and_nothing_is_parked(c):
    assert c.post("/api/idea", {"text": "x" * 2001, "project": "general"})[0] == 413
    assert not c.later.exists()
    assert c.post("/api/idea", {"text": "x" * 2000 + "   ", "project": "general"})[0] == 200  # white space around it is no text
    assert len(later_items()[0]["text"]) == 2000
