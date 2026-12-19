"""projects.py: the shared project list is read the same way by every app, and never mistaken for empty when it is broken."""
import json

import pytest

from isaya_core import places, projects

ONE = {"version": 1, "projects": {"demo": {"name": "Demo", "paths": ["C:\\\\work\\\\demo"], "git_root_commit": None}}}


def test_it_lies_in_the_shared_data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_DATA", str(tmp_path / "data"))
    assert projects.path() == places.data_folder() / "projects.json"
    assert projects.read() == ({"version": 1, "projects": {}}, "")  # missing is empty, and nothing is made
    assert not projects.path().exists()


@pytest.mark.parametrize("text, found", [(json.dumps(ONE), True), ("\ufeff" + json.dumps(ONE), True), ("{broken", False), ("[]", False)])
def test_read(tmp_path, text, found):
    (tmp_path / "projects.json").write_text(text, encoding="utf-8")
    data, why = projects.read(tmp_path)
    assert (data == ONE and why == "") if found else (data is None and why.startswith("projects.json unreadable"))


def test_no_data_folder_is_said(monkeypatch):
    def unset():
        raise places.PlacesError("not set")
    monkeypatch.setattr(places, "data_folder", unset)
    with pytest.raises(places.PlacesError):
        projects.read()
