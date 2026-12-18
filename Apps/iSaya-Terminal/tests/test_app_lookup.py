"""Where the other iSaya apps are (isaya-core's places.app_folder), the one-time copy of the old local.json keys, and the shared ids."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from isaya_terminal import notes  # noqa: E402
import server  # noqa: E402

from isaya_core import ids, places  # noqa: E402


def make_app(folder):
    folder.mkdir(parents=True)
    (folder / "run.py").write_text("# fake", encoding="utf-8")
    return folder


def device():
    return json.loads((Path(os.environ["ISAYA_CORE_HOME"]) / "device.json").read_text(encoding="utf-8"))


def put_device(**data):
    home = Path(os.environ["ISAYA_CORE_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "device.json").write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def clean(tmp_path, monkeypatch):
    """No app variable set, and the core not in a Libs layout, so only device.json can name an app."""
    for var in places.APP_ENV.values():
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(places, "CORE_DIR", tmp_path / "nolibs" / "isaya-core")
    return tmp_path


def test_the_variable_wins(clean, monkeypatch):
    repo = make_app(clean / "A")
    put_device(apps={"iSaya-md": str(clean / "other")})
    monkeypatch.setenv("ISAYA_MD_REPO", str(repo))
    assert server.app_repo("isaya-md") == repo


def test_device_json_names_the_app(clean):
    repo = make_app(clean / "B")
    put_device(apps={"iSaya-db": str(repo)})
    assert server.app_repo("isaya-db") == repo
    assert [a["found"] for a in server.app_list()] == [False, True]


def test_the_libs_layout_is_the_last_step(clean, monkeypatch):
    repo = make_app(clean / "root" / "Apps" / "iSaya-md")
    monkeypatch.setattr(places, "CORE_DIR", clean / "root" / "Libs" / "isaya-core")
    assert server.app_repo("isaya-md") == repo


def test_nothing_found_gives_none_and_the_button_dims_and_open_says_where_to_set_it(clean):
    assert server.app_repo("isaya-md") is None and server.app_repo("nope") is None
    assert [a["found"] for a in server.app_list()] == [False, False]
    code, answer = server.open_app("isaya-md")
    assert code == 409 and "ISAYA_MD_REPO" in answer["msg"] and "device.json" in answer["msg"]


def test_old_local_json_keys_are_not_read(clean, monkeypatch):
    """The old "isaya_md" / "isaya_db" keys in local.json are gone (decision 0016): only device.json and the defaults count."""
    md = make_app(clean / "md")
    monkeypatch.setattr(server, "LOCAL", {"isaya_md": str(md)})
    assert server.app_repo("isaya-md") is None and not hasattr(server, "adopt_app_folders")


def test_importing_the_server_writes_nothing_into_device_json(clean):
    assert not (Path(os.environ["ISAYA_CORE_HOME"]) / "device.json").exists()


def test_the_file_id_is_the_cores_on_the_resolved_path(tmp_path):
    f = tmp_path / "Page.html"
    f.write_text("x")
    assert server.preview_id(f) == ids.file_id(f.resolve())
    assert server.preview_id(str(f).upper()) == server.preview_id(f)


def test_pins_are_keyed_with_the_cores_path_key(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "PINS", tmp_path / "pins.json")
    f = tmp_path / "A.html"
    notes.pins_set(f, [{"x": 0.5, "y": 1, "text": "hi"}])
    assert list(json.loads((tmp_path / "pins.json").read_text())) == [ids.path_key(f)]
    assert notes.pins_get(f)[0]["text"] == "hi" and notes.pins_count() == {ids.path_key(f): 1}
    assert notes.pins_get(str(f).upper())[0]["text"] == "hi"  # case is folded
    notes.pins_set(f, [])
    assert notes.pins_count() == {}
