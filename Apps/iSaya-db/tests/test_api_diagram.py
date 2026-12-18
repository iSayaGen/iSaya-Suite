"""GET /api/s/<id>/diagram: every table and view with columns and foreign keys, in one answer, on the generated demo databases."""
import pytest

from tests.test_api import client, demo, get, isolated, ok, open_file, sid  # noqa: F401  (fixtures)
from tools.make_demo_db import make_demo


@pytest.fixture(scope="module")
def wide(tmp_path_factory):
    return make_demo(tmp_path_factory.mktemp("diagram-wide") / "wide.db", wide=True, rows=200)


def by_name(answer):
    return {t["name"]: t for t in answer["tables"]}


def test_shape_on_demo(client, sid):
    answer = ok(get(client, sid, "diagram"))
    assert list(answer) == ["tables"]
    tables = answer["tables"]
    assert tables
    for t in tables:
        assert set(t) == {"schema", "name", "kind", "columns", "unique_sets", "foreign_keys"}
        assert t["kind"] in ("table", "view")
        for c in t["columns"]:
            assert set(c) == {"name", "type", "pk", "nullable"} and isinstance(c["pk"], bool) and isinstance(c["nullable"], bool)
        for fk in t["foreign_keys"]:
            assert set(fk) == {"id", "columns", "ref_table", "ref_columns"}
            assert set(fk["ref_table"]) == {"schema", "name"}
            assert len(fk["columns"]) == len(fk["ref_columns"]) >= 1


def test_only_tables_and_views_and_matches_schema(client, sid):
    listed = ok(get(client, sid, "schema"))["tables"]
    wanted = {(t["schema"], t["name"]) for t in listed if t["kind"] in ("table", "view")}
    got = {(t["schema"], t["name"]) for t in ok(get(client, sid, "diagram"))["tables"]}
    assert got == wanted
    assert len(got) < len(listed) or all(t["kind"] in ("table", "view") for t in listed)


def test_foreign_keys_match_table_route(client, sid):
    for t in ok(get(client, sid, "diagram"))["tables"]:
        if not t["foreign_keys"]:
            continue
        full = ok(get(client, sid, "table", schema=t["schema"], name=t["name"]))
        assert [fk["id"] for fk in full["foreign_keys"]] == [fk["id"] for fk in t["foreign_keys"]]


def test_demo_has_a_self_reference_and_a_composite_key(client, sid):
    tables = ok(get(client, sid, "diagram"))["tables"]
    fks = [(t["name"], fk) for t in tables for fk in t["foreign_keys"]]
    assert any(fk["ref_table"]["name"] == name for name, fk in fks)
    assert any(len(fk["columns"]) > 1 for _, fk in fks)


def test_wide_demo_has_many_tables(client, wide):
    answer = ok(get(client, open_file(client, wide), "diagram"))
    assert len(answer["tables"]) >= 120
    assert any(t["foreign_keys"] for t in answer["tables"])


def test_unknown_source_is_404(client):
    status, _ = get(client, "0" * 16, "diagram")
    assert status == 404


def test_parameters_are_refused(client, sid):
    status, _ = get(client, sid, "diagram", x="1")
    assert status == 400


def test_no_token_is_refused(client, sid):
    status, _ = client.call("GET", f"/api/s/{sid}/diagram", token=False)
    assert status in (401, 403)


def test_no_path_in_the_body(client, demo, sid):
    ok(get(client, sid, "diagram"))
    body = client.bodies[-1].decode()
    assert str(demo) not in body and str(demo.parent) not in body and "\\\\" not in body


def test_nullable_and_unique_sets(client, sid):
    tables = by_name(ok(get(client, sid, "diagram")))
    tracks = {c["name"]: c for c in tables["tracks"]["columns"]}
    assert tracks["album_id"]["nullable"] is False and tracks["duration_ms"]["nullable"] is True
    assert tables["tracks"]["unique_sets"][0] == ["id"]
    assert ["album_id", "disc_no"] in tables["discs"]["unique_sets"]
    assert ["playlist_id", "track_id"] in tables["playlist_tracks"]["unique_sets"]
    assert tables["album_summary"]["unique_sets"] == []  # a view has none


def test_a_partial_unique_index_is_not_a_unique_set(client, tmp_path):
    import sqlite3
    path = tmp_path / "partial.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE owner (id INTEGER PRIMARY KEY);
        CREATE TABLE pet (id INTEGER PRIMARY KEY, owner_id INTEGER REFERENCES owner(id), tag TEXT, active INTEGER);
        CREATE UNIQUE INDEX pet_owner_active ON pet(owner_id) WHERE active = 1;
        CREATE UNIQUE INDEX pet_tag ON pet(tag);
    """)
    con.commit()
    con.close()
    sid = open_file(client, path)
    flags = {i["name"]: i["partial"] for i in ok(get(client, sid, "table", schema="main", name="pet"))["indexes"]}
    assert flags == {"pet_owner_active": True, "pet_tag": False}
    pet = by_name(ok(get(client, sid, "diagram")))["pet"]
    assert ["owner_id"] not in pet["unique_sets"] and ["tag"] in pet["unique_sets"]
