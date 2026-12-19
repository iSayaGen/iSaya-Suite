"""Hand to harness: the session folder rule, the link, marking pins as sent, and the report from run.py. Nothing real ever starts."""
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

from conftest import REPO, write
from isaya_core import comments
from isaya_md import handoff
from isaya_core.adapters.claude_code import session
from isaya_core.ids import file_id, path_key as key

LONG = "A paragraph with more than enough plain words in it to be pinned and found again."
BODY = f"# Title\n\n{LONG}\n"


@pytest.fixture(autouse=True)
def opened(monkeypatch):
    """Everything that would have been opened. No test can reach the real launcher."""
    seen = []
    monkeypatch.setattr(os, "startfile", seen.append, raising=False)
    monkeypatch.setattr(session, "has_handler", lambda: True)
    return seen


@pytest.fixture
def c(world, serve):
    world.file = write(world.alpha / "a.md", BODY)
    world.code = write(world.beta / "code.md", BODY)
    world.plan = write(world.workbench / "plan.md", BODY)
    world.client = serve(world.app())
    world.store = world.client.app.pins
    return world


def post(world, body, route="/api/handoff"):
    sent = {"Content-Type": "application/json"}
    answer, data = world.client.request("POST", route, body=json.dumps(body).encode(), headers=sent)
    return answer.status, json.loads(data)


def offer(world, path):
    code, answer = world.client.get_json(f"/api/handoff?id={file_id(path)}")
    assert code == 200
    return answer


def start(world, path, **changes):
    """Unless a test says otherwise, the prompt names every ticked pin, as the page's own prompt does."""
    prompt = " ".join(["Do it.", *changes.get("pins", [])])
    return post(world, {"op": "start", "id": file_id(path), "where": "auto", "prompt": prompt, "pins": [], "auto": True, **changes})


def add_pin(world, path):
    return world.store.add(str(path), "note", LONG, 1, "# Title", "paragraph")


def sent_pin(world):
    one = add_pin(world, world.file)
    world.store.send(key(str(world.file)), [one["id"]], True)
    return one


def stored(world, pin_id):
    return world.store._find(world.store.data(), pin_id)[2]


# ---------- the link

def query(target):
    assert target.startswith("claude://code/new?folder=")
    return urllib.parse.parse_qs(urllib.parse.urlsplit(target).query, keep_blank_values=True)


def test_folder_comes_first_and_hostile_text_survives(tmp_path, opened):
    text = 'He said "hi"; 100% & more #tag + plus\nline two & calc.exe'
    assert session.start_session(str(tmp_path), text) == {"mode": "desktop_prefilled", "reason": None}
    [target] = opened
    assert target.index("folder=") < target.index("&q=") and target.count("&") == 1 and "#" not in target and "+" not in target and "\n" not in target
    assert query(target) == {"folder": [str(tmp_path)], "q": [text]}


@pytest.mark.parametrize("prompt, words", [("x" * (session.MAX_PROMPT + 1), "never shortened"), ("€" * 5000, "never shortened")])
def test_what_a_link_cannot_carry_is_a_fallback_and_never_shortened(tmp_path, opened, prompt, words):
    answer = session.start_session(str(tmp_path), prompt)
    assert answer["mode"] == "fallback" and words in answer["reason"] and opened == []


def test_the_longest_prompt_still_fits(tmp_path, opened):
    assert session.start_session(str(tmp_path), "x" * session.MAX_PROMPT)["mode"] == "desktop_prefilled"
    assert query(opened[0])["q"] == ["x" * session.MAX_PROMPT]


@pytest.mark.parametrize("over", [0, 1])
@pytest.mark.parametrize("filler", ["x", "\U0001F600"])
def test_the_prompt_limit_counts_utf16_units(tmp_path, opened, over, filler):
    """An emoji is two units: 14,000 units of them is 7,000 emoji, and the app counts units when it trims."""
    size = session.MAX_PROMPT + over
    # the emoji case stays under the byte limit only with few of them, so most of the prompt is plain letters
    prompt = "x" * (size - 2 * 100) + "\U0001F600" * 100 if filler != "x" else "x" * size
    assert session.units(prompt) == size
    answer = session.start_session(str(tmp_path), prompt)
    assert answer["mode"] == ("fallback" if over else "desktop_prefilled") and bool(opened) is not bool(over)
    if over:
        assert "never shortened" in answer["reason"] and f"{size:,}" in answer["reason"]


@pytest.mark.parametrize("over", [0, 1])
def test_the_link_limit_is_exact_in_bytes(tmp_path, opened, over):
    room = session.MAX_LINK - len(session.link(str(tmp_path), ""))
    euros = room // 9  # € is nine bytes once it is quoted, and one unit, so the prompt limit stays out of it
    prompt = "€" * euros + "a" * (room - euros * 9 + over)
    assert len(session.link(str(tmp_path), prompt)) == session.MAX_LINK + over and session.units(prompt) <= session.MAX_PROMPT
    answer = session.start_session(str(tmp_path), prompt)
    assert answer["mode"] == ("fallback" if over else "desktop_prefilled") and bool(opened) is not bool(over)
    if over:
        assert "never shortened" in answer["reason"]


def test_no_app_is_a_fallback(tmp_path, opened):
    assert session.start_session(str(tmp_path), "hi", handler=lambda: False)["mode"] == "fallback" and opened == []


def test_a_launch_error_is_a_fallback(tmp_path):
    def fail(_):
        raise OSError("no")
    answer = session.start_session(str(tmp_path), "hi", opener=fail)
    assert answer["mode"] == "fallback" and "OSError" in answer["reason"]


@pytest.mark.parametrize("folder", ["relative\\folder", "\\\\server\\share\\x", "C:\\does\\not\\exist-here"])
def test_only_a_local_folder_that_exists(folder, opened):
    assert session.start_session(folder, "hi")["mode"] == "fallback" and opened == []


def test_a_prompt_that_is_not_valid_unicode_is_a_fallback(tmp_path, opened):
    assert session.start_session(str(tmp_path), "bad \ud800 text")["mode"] == "fallback" and opened == []


# ---------- the folder rule

def test_a_workspace_file_starts_in_its_workspace(c):
    answer = offer(c, c.file)
    assert answer["folder"] == str(c.alpha) and "alpha's workspace" in answer["why"]


def test_a_code_file_starts_in_the_projects_workspace(c):
    c.projects["alpha"]["paths"].append(str(c.beta))
    del c.projects["beta"]
    c.write_registry()
    c.client.app.index.refresh_now()
    answer = offer(c, c.code)
    assert answer["folder"] == str(c.alpha) and "code folder" in answer["why"]


def test_a_project_with_no_workspace_says_so_and_opens_nothing(c, opened):
    answer = offer(c, c.code)
    assert answer["folder"] is None and "no workspace" in answer["why"] and answer["create"] == "beta-dev" and answer["choices"] == ["alpha-dev"]
    code, body = start(c, c.code)
    assert code == 422 and body["error"] == "no_workspace" and opened == []


def test_create_makes_the_workspace_and_starts_there(c, opened):
    code, body = start(c, c.code, where=handoff.CREATE)
    folder = c.base / "Workspaces" / "beta-dev"
    assert code == 200 and folder.is_dir() and body["folder"] == str(folder) and query(opened[0])["folder"] == [str(folder)]


def test_create_checks_the_pins_first_and_a_refusal_leaves_no_folder(c, opened):
    folder = c.base / "Workspaces" / "beta-dev"
    assert start(c, c.code, where=handoff.CREATE, pins=["00000000"])[0] == 404 and not folder.exists() and opened == []
    one = add_pin(c, c.code)
    assert start(c, c.code, where=handoff.CREATE, pins=[one["id"]], prompt="names nothing")[0] == 422 and not folder.exists() and opened == []


def test_a_folder_named_create_is_just_a_folder(c, opened):
    picked = c.base / "Workspaces" / "create"
    picked.mkdir()
    answer = offer(c, c.code)
    assert answer["create"] == "beta-dev" and "create" in answer["choices"]
    code, body = start(c, c.code, where="create")
    assert code == 200 and body["folder"] == str(picked) and not (c.base / "Workspaces" / "beta-dev").exists()


def junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def test_a_junction_counts_by_where_it_really_goes(c, opened):
    root = c.base / "Workspaces"
    junction(root / "into-vault", c.vault)
    junction(root / "out", c.outside)
    junction(root / "up", root)
    junction(root / "other-name", c.alpha)
    assert offer(c, c.code)["choices"] == ["alpha-dev", "other-name"]
    for where in ("into-vault", "out", "up"):
        assert post(c, {"op": "open", "id": file_id(c.code), "where": where})[0] == 422
    assert opened == []


def test_create_does_not_reuse_a_junction_out_of_the_rule(c, opened):
    junction(c.base / "Workspaces" / "beta-dev", c.outside)
    assert offer(c, c.code)["create"] is None
    assert start(c, c.code, where=handoff.CREATE)[0] == 422 and opened == []


def test_pick_a_folder_that_was_offered(c, opened):
    code, body = start(c, c.code, where="alpha-dev")
    assert code == 200 and body["folder"] == str(c.alpha)


@pytest.mark.parametrize("where", ["..", "..\\..", "C:\\Windows", "not-offered"])
def test_a_page_can_never_name_a_folder(c, opened, where):
    assert start(c, c.code, where=where)[0] == 422 and opened == []


def test_a_known_workspace_cannot_be_overridden(c, opened):
    assert start(c, c.file, where="beta-dev")[0] == 400 and opened == []


def set_cross(c, name):
    """Sets cross_project_workspace in local.json and lets the running app read it again."""
    c.configure(cross_project_workspace=name)
    from isaya_md import settings
    app = c.client.app
    app.settings = settings.load()
    app.index.settings = app.settings


def test_workbench_without_a_cross_project_setting_explains_and_offers_a_pick(c, opened):
    (c.base / "Workspaces" / "shared-ws").mkdir()  # a folder of that name is not enough: the setting decides
    answer = offer(c, c.plan)
    assert answer["folder"] is None and answer["create"] is None and "cross_project_workspace" in answer["why"]
    assert start(c, c.plan)[0] == 422 and opened == []
    note = write(c.library / "free.md", "# Free\n")
    assert offer(c, note)["folder"] is None and "cross_project_workspace" in offer(c, note)["why"]


def test_an_unusable_cross_project_value_is_ignored_with_a_note(c):
    from isaya_md import newfile, settings
    for bad in ("..", "a/b", "C:x", 5):
        c.configure(cross_project_workspace=bad)
        loaded = settings.load()
        assert loaded.cross_project_workspace is None and any("cross_project_workspace" in r for r in loaded.reasons)
    c.configure(cross_project_workspace="NUL")  # a plain name, but a Windows device name
    assert newfile.cross_name(settings.load()) is None


def test_workbench_without_the_cross_project_workspace_never_opens_a_missing_folder(c, opened):
    set_cross(c, "shared-ws")
    answer = offer(c, c.plan)
    assert answer["folder"] is None and answer["create"] == "shared-ws" and "does not exist yet" in answer["why"]
    assert start(c, c.plan)[0] == 422 and opened == []


def test_workbench_goes_to_the_cross_project_workspace(c):
    set_cross(c, "shared-ws")
    folder = c.base / "Workspaces" / "shared-ws"
    folder.mkdir()
    answer = offer(c, c.plan)
    assert answer["folder"] == str(folder) and "Workbench" in answer["why"] and "no AGENTS.md" in answer["note"]
    write(folder / "AGENTS.md", "rules")
    assert offer(c, c.plan)["note"] is None


def test_knowledge_follows_its_project_property(c):
    note = write(c.library / "tied.md", "---\nproject: ALPHA\n---\n\n# Tied\n")
    answer = offer(c, note)
    assert answer["folder"] == str(c.alpha) and "project: ALPHA" in answer["why"]


@pytest.mark.parametrize("head", ["", "---\nproject: nobody\n---\n\n"])
def test_knowledge_with_no_known_project_goes_to_the_cross_project_workspace(c, head):
    set_cross(c, "shared-ws")
    (c.base / "Workspaces" / "shared-ws").mkdir()
    note = write(c.library / "free.md", f"{head}# Free\n")
    assert offer(c, note)["folder"] == str(c.base / "Workspaces" / "shared-ws")


def test_no_workspaces_folder_offers_nothing(c):
    c.configure(workspaces_root="")
    app = c.client.app
    from isaya_md import settings
    app.settings = settings.load()
    app.index.settings = app.settings
    answer = offer(c, c.plan)
    assert answer["folder"] is None and answer["create"] is None and answer["choices"] == [] and "workspaces_root" in answer["why"] and "device.json" in answer["why"]


# ---------- starting

def test_start_marks_the_pins_as_sent_and_hands_over_the_prompt(c, opened):
    one, two = add_pin(c, c.file), add_pin(c, c.file)
    c.store.set_state(one["id"], "needs", report="old", reason="old")
    words = f"My own words on {one['id']}"
    code, body = start(c, c.file, pins=[one["id"]], auto=False, prompt=words)
    assert code == 200 and body["mode"] == "desktop_prefilled" and query(opened[0])["q"] == [words]
    sent = stored(c, one["id"])
    assert sent["state"] == "sent" and sent["auto"] is False and sent["report"] == "old" and sent["reason"] == "old" and sent["before"] == "needs"
    assert stored(c, two["id"])["state"] == "open"


def test_only_ticked_pins_the_prompt_names_are_sent(c, opened):
    named, dropped, unticked = add_pin(c, c.file), add_pin(c, c.file), add_pin(c, c.file)
    code, _ = start(c, c.file, pins=[named["id"], dropped["id"]], prompt=f"Only {named['id']}, and {unticked['id']} is not ticked.")
    assert code == 200 and len(opened) == 1
    assert [stored(c, p["id"])["state"] for p in (named, dropped, unticked)] == ["sent", "open", "open"]


def test_ticks_of_which_the_prompt_names_none_start_nothing(c, opened):
    one = add_pin(c, c.file)
    code, body = start(c, c.file, pins=[one["id"]], prompt="Words with no id in them")
    assert code == 422 and body["error"] == "none_named" and "names none" in body["reason"] and opened == [] and stored(c, one["id"])["state"] == "open"


def test_an_id_inside_a_longer_word_does_not_count(c, opened):
    one = add_pin(c, c.file)
    assert start(c, c.file, pins=[one["id"]], prompt=f"x{one['id']}")[0] == 422 and start(c, c.file, pins=[one["id"]], prompt=f"{one['id']}f")[0] == 422 and opened == []


def test_no_ticks_at_all_still_starts(c, opened):
    assert start(c, c.file, prompt="Help me with this file.")[0] == 200 and len(opened) == 1


def test_not_sent_after_all_puts_the_pin_back_with_its_question(c, opened):
    one = add_pin(c, c.file)
    c.store.send(key(str(c.file)), [one["id"]], True)
    c.store.answer(one["id"], "needs-you", "Which one?")
    assert start(c, c.file, pins=[one["id"]], prompt=f"{one['id']}: my own words")[0] == 200
    assert stored(c, one["id"])["state"] == "sent" and stored(c, one["id"])["reason"] == "Which one?"
    start(c, c.file, pins=[one["id"]], prompt=f"{one['id']}: again")  # sent twice: it still goes back to what it was before the first
    code, _ = post(c, {"op": "reopen", "id": one["id"]}, route="/api/pin")
    pin = stored(c, one["id"])
    assert code == 200 and pin["state"] == "needs" and pin["reason"] == "Which one?" and "before" not in pin and "auto" not in pin
    assert c.client.app.pins_view()["files"][file_id(c.file)][0]["reason"] == "Which one?"


def test_an_open_pin_goes_back_to_open(c, opened):
    one = add_pin(c, c.file)
    start(c, c.file, pins=[one["id"]])
    assert post(c, {"op": "reopen", "id": one["id"]}, route="/api/pin")[0] == 200 and stored(c, one["id"])["state"] == "open"


@pytest.mark.parametrize("state", ["open", "needs", "review", "done"])
def test_only_a_sent_pin_can_be_taken_back(c, state):
    one = add_pin(c, c.file)
    c.store.set_state(one["id"], state)
    code, body = post(c, {"op": "reopen", "id": one["id"]}, route="/api/pin")
    assert code == 409 and body["error"] == "not_sent" and stored(c, one["id"])["state"] == state


def test_open_again_keeps_the_text_the_report_and_the_reason(c):
    one = add_pin(c, c.file)
    c.store.set_state(one["id"], "done", report="Fixed it", reason="because")
    assert post(c, {"op": "undone", "id": one["id"]}, route="/api/pin")[0] == 200
    pin = stored(c, one["id"])
    assert pin["state"] == "open" and pin["text"] == one["text"] and pin["report"] == "Fixed it" and pin["reason"] == "because"


@pytest.mark.parametrize("state", ["open", "sent", "needs", "review"])
def test_only_a_done_pin_can_be_opened_again(c, state):
    one = add_pin(c, c.file)
    c.store.set_state(one["id"], state)
    code, body = post(c, {"op": "undone", "id": one["id"]}, route="/api/pin")
    assert code == 409 and body["error"] == "not_done" and stored(c, one["id"])["state"] == state


def test_open_again_on_a_pin_that_is_gone(c):
    assert post(c, {"op": "undone", "id": "00000000"}, route="/api/pin")[0] == 404


def test_any_state_can_be_ticked_off(c):
    for state in ("open", "sent", "needs", "review"):
        one = add_pin(c, c.file)
        c.store.set_state(one["id"], state)
        assert post(c, {"op": "done", "id": one["id"]}, route="/api/pin")[0] == 200 and stored(c, one["id"])["state"] == "done"


def test_an_old_pin_sent_before_this_was_stored_goes_back_to_open(c):
    one = add_pin(c, c.file)
    c.store.set_state(one["id"], "sent")
    c.store.reopen(one["id"])
    assert stored(c, one["id"])["state"] == "open"


def test_a_pin_that_went_away_stops_everything(c, opened):
    one = add_pin(c, c.file)
    code, _ = start(c, c.file, pins=[one["id"], "00000000"])
    assert code == 404 and opened == [] and stored(c, one["id"])["state"] == "open"


def test_a_pin_of_another_file_stops_everything(c, opened):
    other = add_pin(c, c.code)
    assert start(c, c.file, pins=[other["id"]])[0] == 404 and opened == []


def test_the_fallback_still_marks_as_sent_and_says_why(c, opened, monkeypatch):
    monkeypatch.setattr(session, "has_handler", lambda: False)
    one = add_pin(c, c.file)
    code, body = start(c, c.file, pins=[one["id"]])
    assert code == 200 and body["mode"] == "fallback" and "installed" in body["reason"] and opened == [] and stored(c, one["id"])["state"] == "sent"


def test_open_opens_the_session_folder(c, opened):
    code, _ = post(c, {"op": "open", "id": file_id(c.file), "where": "auto"})
    assert code == 200 and opened == [str(c.alpha)]


@pytest.mark.parametrize("folder", ["\\\\server\\share\\x", "\\\\?\\UNC\\server\\share\\x"])
def test_open_refuses_a_network_folder_as_start_does(c, opened, monkeypatch, folder):
    monkeypatch.setattr(handoff, "place", lambda *_: handoff.Place(Path(folder), "why"))
    code, body = post(c, {"op": "open", "id": file_id(c.file), "where": "auto"})
    assert code == 422 and body["error"] == "not_local" and opened == []


@pytest.mark.parametrize("change", [{"prompt": "  "}, {"prompt": 3}, {"pins": ["nope"]}, {"pins": "x"}, {"auto": "yes"}, {"where": 3}, {"op": "other"}, {"id": "zz"}])
def test_bad_requests(c, opened, change):
    assert start(c, c.file, **change)[0] == 400 and opened == []


def test_the_guards_hold(c, opened):
    body = json.dumps({"op": "start", "id": file_id(c.file), "prompt": "x"}).encode()
    answer, _ = c.client.request("POST", "/api/handoff", body=body, headers={"Content-Type": "application/json"}, token=False)
    assert answer.status == 403 and opened == []
    answer, _ = c.client.request("POST", "/api/handoff", body=body, headers={"Content-Type": "application/json", "Origin": "https://evil.example"})
    assert answer.status == 403 and opened == []


def test_a_file_not_in_the_list(c):
    code, _ = c.client.get_json("/api/handoff?id=0123456789abcdef")
    assert code == 404


def test_the_md_is_never_touched(c):
    one = add_pin(c, c.file)
    before = c.file.read_bytes()
    start(c, c.file, pins=[one["id"]])
    assert c.file.read_bytes() == before


def test_the_command_runs_where_an_agent_can_see_it(tmp_path, monkeypatch):
    write(tmp_path / "python.exe")
    monkeypatch.setattr(sys, "executable", str(write(tmp_path / "pythonw.exe")))
    assert handoff.pin_command() == f'"{tmp_path / "python.exe"}" "{REPO / "run.py"}" pin'


# ---------- the report

@pytest.fixture
def run_pin(c, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(REPO))
    import run

    def go(*args):
        code = run.main(["pin", *args])
        return code, capsys.readouterr()
    return go


@pytest.mark.parametrize("word, state", [("done", "done"), ("needs-you", "needs"), ("to-review", "review")])
def test_the_three_words(c, run_pin, word, state):
    one = sent_pin(c)
    code, out = run_pin(one["id"], word, "what happened")
    assert code == 0 and out.out.strip() == f"Pin {one['id']}: {state}"
    pin = stored(c, one["id"])
    assert pin["state"] == state and pin["reason" if state == "needs" else "report"] == "what happened" and "before" not in pin


@pytest.mark.parametrize("state", ["open", "needs", "review", "done"])
def test_a_report_on_a_pin_that_was_not_handed_over_changes_nothing(c, run_pin, state):
    one = add_pin(c, c.file)
    c.store.set_state(one["id"], state, reason="kept")
    before = stored(c, one["id"]).copy()
    code, out = run_pin(one["id"], "done", "stray")
    assert code == 1 and f"its state is {state}" in out.err and "Nothing was changed" in out.err and not out.out and stored(c, one["id"]) == before


def test_a_second_report_on_the_same_hand_off_is_refused(c, run_pin):
    one = sent_pin(c)
    assert run_pin(one["id"], "needs-you", "a question")[0] == 0
    code, out = run_pin(one["id"], "done", "late")
    assert code == 1 and "its state is needs" in out.err and stored(c, one["id"])["reason"] == "a question" and "report" not in stored(c, one["id"])


def test_a_reason_over_the_limit_is_refused_and_never_cut(c, run_pin):
    one = sent_pin(c)
    code, out = run_pin(one["id"], "done", "x" * (comments.MAX_TEXT + 1))
    assert code == 1 and "shorter" in out.err and not out.out and stored(c, one["id"])["state"] == "sent" and "report" not in stored(c, one["id"])
    code, _ = run_pin(one["id"], "done", "x" * comments.MAX_TEXT)
    assert code == 0 and stored(c, one["id"])["report"] == "x" * comments.MAX_TEXT


def test_a_needs_you_shows_on_pick_up_with_its_reason(c, run_pin):
    one = sent_pin(c)
    run_pin(one["id"], "needs-you", "Which one do you want?")
    pin = c.client.app.pins_view()["files"][file_id(c.file)][0]
    assert pin["state"] == "needs" and pin["reason"] == "Which one do you want?"


def test_with_auto_tick_off_done_waits_for_the_person(c, run_pin):
    one = add_pin(c, c.file)
    c.store.send(key(str(c.file)), [one["id"]], False)
    code, out = run_pin(one["id"], "done", "finished")
    assert code == 0 and "auto-tick is off" in out.out and stored(c, one["id"])["state"] == "review"


def test_with_auto_tick_on_done_is_done(c, run_pin):
    one = add_pin(c, c.file)
    c.store.send(key(str(c.file)), [one["id"]], True)
    assert run_pin(one["id"], "done")[0] == 0 and stored(c, one["id"])["state"] == "done"


def test_a_new_answer_replaces_the_old_one(c, run_pin):
    one = sent_pin(c)
    run_pin(one["id"], "needs-you", "a question")
    c.store.send(key(str(c.file)), [one["id"]], True)
    assert stored(c, one["id"])["reason"] == "a question"  # it stays until the new report comes
    run_pin(one["id"], "done", "answered")
    pin = stored(c, one["id"])
    assert pin["report"] == "answered" and "reason" not in pin


@pytest.mark.parametrize("pin_id", ["00000000", "not-an-id"])
def test_an_unknown_pin_fails_where_the_agent_can_see_it(c, run_pin, pin_id):
    code, out = run_pin(pin_id, "done")
    assert code == 1 and out.err.strip() and not out.out


def test_a_store_that_cannot_be_written_fails_where_the_agent_can_see_it(c, run_pin, monkeypatch):
    one = sent_pin(c)

    def fail(_self, *_a):
        raise comments.StoreError("Comments could not be saved.")
    monkeypatch.setattr(comments.Comments, "_write", fail)
    code, out = run_pin(one["id"], "done")
    assert code == 1 and "could not be saved" in out.err


def test_a_word_outside_the_three_is_refused(c, run_pin):
    one = add_pin(c, c.file)
    with pytest.raises(SystemExit) as stop:
        run_pin(one["id"], "finished")
    assert stop.value.code != 0 and stored(c, one["id"])["state"] == "open"


def test_a_code_file_no_project_owns_goes_to_the_cross_project_workspace(world):
    world.configure(cross_project_workspace="shared-ws")
    folder = world.base / "Workspaces" / "shared-ws"
    folder.mkdir()
    app = world.app()
    row = {"source": "code", "project": None, "name": "README.md", "repo": "mono", "props": {}}
    got = handoff.place(app, app.index.current(), row)
    assert str(got.folder) == str(folder) and "Code folder (mono)" in got.why and "no registered project" in got.why
