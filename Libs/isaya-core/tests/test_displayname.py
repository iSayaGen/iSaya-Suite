"""The display name: what may be a name, when the question counts as answered, and how it gets into a page."""
import json

import pytest

from isaya_core import displayname, store


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    folder = tmp_path / "data"
    folder.mkdir()
    monkeypatch.setenv("ISAYA_DATA", str(folder))
    return folder


def put(data, value):
    (data / displayname.NAME).write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def test_without_a_name_the_apps_keep_the_brand_and_the_question_is_open(data):
    assert displayname.name() == "" and not displayname.asked()
    assert [displayname.app_name(a) for a in ("iSaya-Terminal", "iSaya-md", "iSaya-db")] == ["iSaya Terminal", "iSaya md", "iSaya db"]
    assert list(data.iterdir()) == []  # reading makes nothing


def test_a_saved_name_shows_in_every_app(data):
    assert displayname.save("  Nova   Lee ") == "Nova Lee"
    assert displayname.name() == "Nova Lee" and displayname.asked()
    assert displayname.app_name("iSaya-md") == "Nova Lee md"
    assert json.loads((data / "profile.json").read_text(encoding="utf-8")) == {"format": 1, "name": "Nova Lee"}


@pytest.mark.parametrize("kept", ["", "   ", "iSaya", "ISAYA"])
def test_keeping_the_brand_is_an_answer_too(kept):
    assert displayname.save(kept) == "" and displayname.asked()
    assert displayname.app_name("iSaya-db") == "iSaya db"


@pytest.mark.parametrize("text", ["José", "李雷", "O'Neil & Co", "👩‍💻", "x" * displayname.MAX])
def test_names_of_every_kind_are_fine(text):
    assert displayname.save(text) == text == displayname.name()


@pytest.mark.parametrize("text", ["x" * (displayname.MAX + 1), "a\x00b", "a‮b", "a​b", "\ud800", None, 7, ["x"]])
def test_what_cannot_be_a_name_is_refused_and_nothing_is_written(data, text):
    with pytest.raises(ValueError):
        displayname.save(text)
    assert list(data.iterdir()) == []


@pytest.mark.parametrize("content", ["{broken", "", "[]", {"format": 1, "name": 5}, {"format": 1, "name": "a‮b"}, {"name": "Nova"},
                                     {"format": 2, "name": "Nova"}])
def test_a_file_that_makes_no_sense_shows_the_brand_and_asks_nobody(data, content):
    put(data, content)
    assert displayname.name() == "" and displayname.asked()


def test_without_a_data_folder_the_brand_shows_and_nobody_is_asked(monkeypatch):
    monkeypatch.delenv("ISAYA_DATA")  # under pytest the real folder is refused: the same error as a device without setup
    assert displayname.name() == "" and displayname.asked()


def test_saving_keeps_fields_it_does_not_know_and_a_broken_file(data):
    put(data, {"format": 1, "name": "Nova", "later": [1]})
    displayname.save("Kai")
    assert json.loads((data / "profile.json").read_text(encoding="utf-8")) == {"format": 1, "name": "Kai", "later": [1]}
    put(data, "{broken")
    displayname.save("Nova")
    assert displayname.name() == "Nova"
    assert [p.read_text(encoding="utf-8") for p in data.glob("profile.broken-*.json")] == ["{broken"]


def test_a_newer_format_is_never_overwritten(data):
    put(data, {"format": 2, "name": "Nova"})
    with pytest.raises(ValueError, match="newer"):
        displayname.save("Kai")
    assert json.loads((data / "profile.json").read_text(encoding="utf-8")) == {"format": 2, "name": "Nova"}


def test_a_busy_file_is_an_error_not_a_lost_name(data, monkeypatch):
    monkeypatch.setattr(store, "LOCK_WAIT", 0.05)
    with store.locked(data / displayname.LOCK):
        with pytest.raises(store.StoreError):
            displayname.save("Nova")


def test_the_name_goes_into_a_page_escaped():
    page = b'<title>__ISAYA_NAME__ md</title><meta name="isaya-name" content="__ISAYA_NAME__">'
    assert displayname.fill(page) == b'<title>iSaya md</title><meta name="isaya-name" content="iSaya">'
    displayname.save('"><script>x()')
    filled = displayname.fill(page).decode("utf-8")
    assert "<script>" not in filled and filled.count("&quot;&gt;&lt;script&gt;x()") == 2


def test_a_folder_can_be_given_for_setup(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    displayname.save("Nova", other)
    assert displayname.name(other) == "Nova" and displayname.asked(other)
    assert displayname.name() == "" and not displayname.asked()
