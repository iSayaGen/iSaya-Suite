"""Saved queries: the store (`queries.py`) and its routes on a real server. Save, list, rename, delete, undo-recreate, limits,
a broken file kept aside, sources kept apart, the guards, and no path in any answer."""
import json
import os
import sqlite3

import pytest

from isaya_db import queries as queries_module
from isaya_db.queries import MAX_NAME, MAX_PER_SOURCE, MAX_SQL, Queries, QueriesError
from tests.test_server import client, db, isolated, status  # noqa: F401  (fixtures)

A, B = "a" * 16, "b" * 16


@pytest.fixture
def store(tmp_path):
    return Queries(tmp_path / "home")


@pytest.fixture
def sid(client, db):
    return client.post_json("/api/open", {"path": str(db)})[1]["id"]


# ---- the store

def test_save_list_newest_first(store):
    first = store.save(A, "one", "SELECT 1", now=1)
    second = store.save(A, "two", "SELECT 2\nFROM t", now=2)
    assert store.listing(A) == [second, first]
    assert set(first) == {"id", "name", "sql", "updated"} and len(first["id"]) == 16


def test_missing_file_is_an_empty_list(store):
    assert store.listing(A) == []


def test_rename_keeps_the_id_and_created(store, tmp_path):
    item = store.save(A, "old", "SELECT 1", now=1)
    renamed = store.save(A, "  new  ", "SELECT 1", item["id"], now=5)
    assert renamed["id"] == item["id"] and renamed["name"] == "new" and renamed["updated"] == 5
    assert len(store.listing(A)) == 1
    stored = json.loads(store.file.read_text(encoding="utf-8"))[A][0]
    assert stored["created"] == 1 and stored["updated"] == 5


def test_delete_and_undo_recreate_with_the_same_id(store):
    item = store.save(A, "q", "SELECT 1", now=1)
    store.delete(A, item["id"])
    assert store.listing(A) == []
    store.delete(A, item["id"])  # twice is fine
    back = store.save(A, "q", "SELECT 1", item["id"], now=2)
    assert back["id"] == item["id"] and store.listing(A) == [back]


def test_two_sources_are_kept_apart(store):
    store.save(A, "in a", "SELECT 1")
    store.save(B, "in b", "SELECT 2")
    assert [i["name"] for i in store.listing(A)] == ["in a"] and [i["name"] for i in store.listing(B)] == ["in b"]
    store.delete(A, store.listing(A)[0]["id"])
    assert [i["name"] for i in store.listing(B)] == ["in b"]


@pytest.mark.parametrize("name", ["", "   ", "x" * (MAX_NAME + 1), "a\nb", "a\x00b", 5, None])
def test_bad_names_are_refused(store, name):
    with pytest.raises(QueriesError) as e:
        store.save(A, name, "SELECT 1")
    assert e.value.status == 400 and not store.file.exists()


@pytest.mark.parametrize("sql", ["", "  \n ", "x" * (MAX_SQL + 1), 5, None])
def test_bad_sql_is_refused(store, sql):
    with pytest.raises(QueriesError) as e:
        store.save(A, "n", sql)
    assert e.value.status == 400


def test_the_limits_themselves_are_fine(store):
    store.save(A, "n" * MAX_NAME, "x" * MAX_SQL)
    assert len(store.listing(A)) == 1


@pytest.mark.parametrize("item_id", ["", "abc", "G" * 16, "a" * 17, 5])
def test_bad_ids_are_refused(store, item_id):
    with pytest.raises(QueriesError):
        store.save(A, "n", "SELECT 1", item_id)
    with pytest.raises(QueriesError):
        store.delete(A, item_id)


def test_at_most_200_per_source(store):
    for i in range(MAX_PER_SOURCE):
        store.save(A, f"q{i}", "SELECT 1", now=i)
    with pytest.raises(QueriesError) as e:
        store.save(A, "one more", "SELECT 1")
    assert e.value.status == 400 and e.value.error == "too_many"
    first = store.listing(A)[0]
    assert store.save(A, "renamed", "SELECT 1", first["id"])["name"] == "renamed"  # an update is not a new item
    store.save(B, "other source", "SELECT 1")


@pytest.mark.parametrize("text", ["", "{not json", "[]", '"text"', "null", '{"a": 5}'])
def test_a_broken_file_is_kept_aside_and_the_store_starts_empty(store, text):
    store.file.parent.mkdir(parents=True)
    store.file.write_text(text, encoding="utf-8")
    assert store.listing(A) == []
    asides = [p for p in store.file.parent.iterdir() if p.name.startswith("queries.broken-")]
    assert len(asides) == 1 and asides[0].read_text(encoding="utf-8") == text and not store.file.exists()
    item = store.save(A, "fresh", "SELECT 1")
    assert store.listing(A) == [item]


def test_a_file_that_is_not_text_is_kept_aside_too(store):
    store.file.parent.mkdir(parents=True)
    store.file.write_bytes(b"\xff\xfe\x00 not utf-8 \x80")
    assert store.listing(A) == []
    assert any(p.name.startswith("queries.broken-") for p in store.file.parent.iterdir())


def test_a_file_that_cannot_be_read_fails_the_change_and_loses_nothing(store, monkeypatch):
    item = store.save(A, "keep", "SELECT 1")
    before = store.file.read_bytes()

    def locked(self, *a, **k):
        raise PermissionError("another program has it open")
    monkeypatch.setattr(type(store.file), "read_text", locked)
    for call in (lambda: store.listing(A), lambda: store.save(A, "x", "SELECT 2"), lambda: store.delete(A, item["id"])):
        with pytest.raises(QueriesError) as e:
            call()
        assert e.value.status == 503
    monkeypatch.undo()
    assert store.file.read_bytes() == before
    assert not [p for p in store.file.parent.iterdir() if "broken" in p.name]


def test_a_broken_file_that_cannot_be_set_aside_is_not_overwritten(store, monkeypatch):
    store.file.parent.mkdir(parents=True)
    store.file.write_text("{broken", encoding="utf-8")

    def locked(a, b):
        raise PermissionError("locked")
    monkeypatch.setattr(queries_module.os, "replace", locked)
    with pytest.raises(QueriesError):
        store.save(A, "n", "SELECT 1")
    assert store.file.read_text(encoding="utf-8") == "{broken"


def test_a_failed_write_keeps_the_old_file_and_leaves_no_temporary(store, monkeypatch):
    item = store.save(A, "keep", "SELECT 1")
    real = os.replace

    def locked(a, b):
        raise PermissionError("locked")
    monkeypatch.setattr(queries_module.os, "replace", locked)
    with pytest.raises(QueriesError):
        store.save(A, "new", "SELECT 2")
    monkeypatch.setattr(queries_module.os, "replace", real)
    assert store.listing(A) == [item]
    assert sorted(p.name for p in store.file.parent.iterdir()) == ["queries.json"]


def test_items_of_other_sources_and_bad_items_survive_a_write(store):
    store.file.parent.mkdir(parents=True)
    good = {"id": "1" * 16, "name": "n", "sql": "SELECT 1", "created": 1, "updated": 1}
    store.file.write_text(json.dumps({B: [good, "junk"], A: [5, good]}), encoding="utf-8")
    assert [i["id"] for i in store.listing(A)] == ["1" * 16]
    store.save(A, "new", "SELECT 2")
    assert json.loads(store.file.read_text(encoding="utf-8"))[B] == [good, "junk"]


def _stored(store, source_id):
    return json.loads(store.file.read_text(encoding="utf-8"))[source_id]


def test_bad_items_of_this_source_are_written_back_as_found(store):
    """A hand-edited item that fails the check is never shown, and a save, rename or delete keeps it, in its place."""
    store.file.parent.mkdir(parents=True)
    good = {"id": "1" * 16, "name": "n", "sql": "SELECT 1", "created": 1, "updated": 1}
    bad = [{"id": "2" * 16, "name": "", "sql": "SELECT 2", "created": 1, "updated": 1}, "junk", 7, None,
           {"id": "not hex", "name": "x", "sql": "SELECT 3", "created": 1, "updated": 1}, {"id": "3" * 16, "sql": "SELECT 4"}]
    store.file.write_text(json.dumps({A: [bad[0], good, *bad[1:]]}), encoding="utf-8")
    assert [i["id"] for i in store.listing(A)] == ["1" * 16]
    made = store.save(A, "new", "SELECT 5", now=2)
    assert _stored(store, A)[:-1] == [bad[0], good, *bad[1:]]
    store.save(A, "renamed", "SELECT 1", "1" * 16, now=3)
    assert [x for x in _stored(store, A) if x not in bad][0]["name"] == "renamed"
    assert [x for x in _stored(store, A) if x in bad] == bad
    store.delete(A, made["id"])
    store.delete(A, "2" * 16)  # the bad item's id: not a shown item, so nothing happens
    store.delete(A, "3" * 16)
    stored = _stored(store, A)
    assert stored[0] == bad[0] and stored[2:] == bad[1:] and stored[1]["id"] == "1" * 16


def test_a_save_with_the_id_of_a_bad_item_makes_a_new_one_and_keeps_the_bad(store):
    store.file.parent.mkdir(parents=True)
    bad = {"id": "2" * 16, "name": "", "sql": "SELECT 2", "created": 1, "updated": 1}
    store.file.write_text(json.dumps({A: [bad]}), encoding="utf-8")
    store.save(A, "undo", "SELECT 9", "2" * 16, now=5)
    stored = _stored(store, A)
    assert stored[0] == bad and stored[1]["name"] == "undo" and len(stored) == 2
    assert [(i["id"], i["name"]) for i in store.listing(A)] == [("2" * 16, "undo")]


def test_a_valid_item_keeps_its_extra_keys(store):
    store.file.parent.mkdir(parents=True)
    good = {"id": "1" * 16, "name": "n", "sql": "SELECT 1", "created": 1, "updated": 1, "note": "mine", "tags": ["a"]}
    other = {**good, "id": "4" * 16, "extra": {"x": 1}}
    store.file.write_text(json.dumps({A: [good, other]}), encoding="utf-8")
    store.save(A, "renamed", "SELECT 2", "1" * 16, now=7)
    first, second = _stored(store, A)
    assert first == {**good, "name": "renamed", "sql": "SELECT 2", "updated": 7}
    assert second == other
    assert set(store.listing(A)[0]) == {"id", "name", "sql", "updated"}  # extra keys are never shown


def test_bad_items_do_not_count_against_the_limit(store):
    store.file.parent.mkdir(parents=True)
    store.file.write_text(json.dumps({A: ["junk"] * (MAX_PER_SOURCE + 5)}), encoding="utf-8")
    store.save(A, "one", "SELECT 1")
    assert len(_stored(store, A)) == MAX_PER_SOURCE + 6


# ---- the routes

def post(client, sid, name, body, **kw):
    return client.post_json(f"/api/s/{sid}/queries/{name}", body, **kw)


def test_save_list_rename_delete_undo_over_http(client, sid):
    assert client.get_json(f"/api/s/{sid}/queries") == []
    code, item = post(client, sid, "save", {"name": "first", "sql": "SELECT 1"})
    assert code == 200 and set(item) == {"id", "name", "sql", "updated"}
    code, renamed = post(client, sid, "save", {"name": "renamed", "sql": "SELECT 1", "id": item["id"]})
    assert code == 200 and renamed["id"] == item["id"]
    assert [i["name"] for i in client.get_json(f"/api/s/{sid}/queries")] == ["renamed"]
    assert post(client, sid, "delete", {"id": item["id"]}) == (200, {"ok": True})
    assert client.get_json(f"/api/s/{sid}/queries") == []
    code, back = post(client, sid, "save", {"name": "renamed", "sql": "SELECT 1", "id": item["id"]})
    assert code == 200 and back["id"] == item["id"]
    assert [i["id"] for i in client.get_json(f"/api/s/{sid}/queries")] == [item["id"]]


@pytest.mark.parametrize("body", [{}, {"name": "n"}, {"sql": "SELECT 1"}, {"name": "", "sql": "SELECT 1"}, {"name": "n", "sql": ""},
                                  {"name": "x" * 81, "sql": "SELECT 1"}, {"name": "n", "sql": "x" * 100_001},
                                  {"name": "n", "sql": "SELECT 1", "id": "zz"}, {"name": "n", "sql": "SELECT 1", "extra": 1},
                                  {"name": 5, "sql": "SELECT 1"}, {"name": "n", "sql": "SELECT 1", "id": 5}])
def test_save_limits_are_400(client, sid, body):
    code, answer = post(client, sid, "save", body)
    assert code == 400 and answer["error"] in ("bad_request",)
    assert client.get_json(f"/api/s/{sid}/queries") == []


@pytest.mark.parametrize("body", [{}, {"id": 5}, {"id": "abc"}, {"id": "a" * 16, "x": 1}])
def test_delete_bodies_are_exact(client, sid, body):
    assert post(client, sid, "delete", body)[0] == 400


def test_a_long_query_fits_the_route(client, sid):
    code, item = post(client, sid, "save", {"name": "long", "sql": "SELECT '" + "é" * 99_000 + "'"})
    assert code == 200 and len(client.get_json(f"/api/s/{sid}/queries")[0]["sql"]) == len(item["sql"])


def test_the_201st_is_a_400_with_words(client, sid):
    for i in range(MAX_PER_SOURCE):
        client.app.queries.save(sid, f"q{i}", "SELECT 1")
    code, answer = post(client, sid, "save", {"name": "more", "sql": "SELECT 1"})
    assert code == 400 and answer["error"] == "too_many" and "200" in answer["reason"]


def test_an_unknown_source_is_404(client):
    assert client.get("/api/s/" + "0" * 16 + "/queries")[0].status == 404
    code, answer = post(client, "0" * 16, "save", {"name": "n", "sql": "SELECT 1"})
    assert code == 404 and answer["error"] == "unknown_source"
    assert post(client, "0" * 16, "delete", {"id": "a" * 16})[0] == 404
    assert not client.app.queries.file.exists()


def test_two_sources_are_kept_apart_over_http(client, db, tmp_path):
    first = client.post_json("/api/open", {"path": str(db)})[1]["id"]
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE u (id INTEGER)").connection.close()
    second = client.post_json("/api/open", {"path": str(other)})[1]["id"]
    post(client, first, "save", {"name": "mine", "sql": "SELECT 1"})
    assert client.get_json(f"/api/s/{second}/queries") == []
    assert [i["name"] for i in client.get_json(f"/api/s/{first}/queries")] == ["mine"]


def test_a_broken_file_over_http_is_an_empty_list(client, sid):
    file = client.app.queries.file
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("{broken", encoding="utf-8")
    assert client.get_json(f"/api/s/{sid}/queries") == []
    assert post(client, sid, "save", {"name": "n", "sql": "SELECT 1"})[0] == 200
    assert any(p.name.startswith("queries.broken-") for p in file.parent.iterdir())


def test_a_store_that_cannot_be_read_is_503_not_a_crash(client, sid, monkeypatch):
    post(client, sid, "save", {"name": "n", "sql": "SELECT 1"})

    def locked(self, *a, **k):
        raise PermissionError("locked")
    monkeypatch.setattr(type(client.app.queries.file), "read_text", locked)
    code, answer = post(client, sid, "save", {"name": "m", "sql": "SELECT 2"})
    assert code == 503 and answer["error"] == "store_unavailable"
    assert client.get("/api/s/" + sid + "/queries")[0].status == 503


@pytest.mark.parametrize("name", ["", "/save", "/delete"])
def test_every_saved_query_route_needs_the_token(client, sid, name):
    post(client, sid, "save", {"name": "n", "sql": "SELECT 1"})
    url = f"/api/s/{sid}/queries{name}"
    item_id = client.get_json(f"/api/s/{sid}/queries")[0]["id"]
    body = {"id": item_id} if name == "/delete" else {"name": "x", "sql": "SELECT 2"}
    if name:
        assert status(client.post(url, body, token=False)) == 403
        assert status(client.post(url, body, token=False, headers={"X-Isaya-Db-Token": "wrong"})) == 403
    else:
        assert status(client.get(url, token=False)) == 403
    assert [i["name"] for i in client.get_json(f"/api/s/{sid}/queries")] == ["n"]


def test_cross_site_and_foreign_origin_are_refused(client, sid):
    body = {"name": "x", "sql": "SELECT 2"}
    for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Origin": "http://evil.example"}, {"Host": "evil.example"}):
        assert status(client.post(f"/api/s/{sid}/queries/save", body, headers=headers)) == 403
        assert status(client.post(f"/api/s/{sid}/queries/delete", {"id": "a" * 16}, headers=headers)) == 403
        if "Origin" not in headers:  # a GET carries no Origin check anywhere in this server
            assert status(client.get(f"/api/s/{sid}/queries", headers=headers)) == 403
    assert client.get_json(f"/api/s/{sid}/queries") == []


def test_other_methods_and_paths_are_404(client, sid):
    assert client.get(f"/api/s/{sid}/queries/save")[0].status == 404
    assert client.post(f"/api/s/{sid}/queries", {})[0].status == 404
    assert client.get(f"/api/s/{sid}/queries/other")[0].status == 404


def test_no_answer_holds_a_path_and_the_data_stays_out_of_the_database(client, sid, db, tmp_path):
    before = db.read_bytes()
    answers = [client.get(f"/api/s/{sid}/queries")[1], client.post(f"/api/s/{sid}/queries/save", {"name": "n", "sql": "SELECT 1"})[1],
               client.post(f"/api/s/{sid}/queries/save", {"name": "", "sql": "x"})[1], client.get("/api/s/" + "0" * 16 + "/queries")[1],
               client.post(f"/api/s/{sid}/queries/delete", {"id": "a" * 16})[1]]
    for text in {str(db), str(db.parent), str(tmp_path), db.as_posix(), "queries.json"}:
        assert all(text.encode() not in a for a in answers)
    assert db.read_bytes() == before
