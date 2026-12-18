"""Runs the shared source contract on the fake adapter, plus fake and registry specifics."""
import json

import pytest

from isaya_db.adapters import open_source, register
from isaya_db.adapters.fake import FakeSource
from isaya_db.source import Filter, Sort, SourceError, SourceRef, TableId
from tests.contract import DATASET, SourceContract


class TestFakeContract(SourceContract):
    @pytest.fixture
    def make_source(self):
        return lambda data: FakeSource(data)


def test_fake_change_token_moves():
    s = FakeSource()
    before = s.change_token()
    s.bump()
    assert s.change_token() != before


def test_fake_has_no_query_capability():
    assert "query" not in FakeSource().capabilities


def test_registry_opens_fake():
    with open_source(SourceRef("fake", "demo")) as s:
        assert isinstance(s, FakeSource)
        assert set(s.list_schemas()) == set(DATASET)
    with open_source(SourceRef("fake", "x", {"data": {"s": {}}})) as s:
        assert s.list_schemas() == ["s"]


def test_registry_unknown_kind_and_register():
    with pytest.raises(SourceError) as e:
        open_source(SourceRef("nope", "x"))
    assert e.value.code == "bad_request"
    register("fake2", lambda ref: FakeSource())
    assert isinstance(open_source(SourceRef("fake2", "x")), FakeSource)


def test_source_ref_id():
    a = SourceRef("sqlite", "/some/where.db")
    assert a.id == SourceRef("sqlite", "/some/where.db", {"x": 1}).id
    assert len(a.id) == 16 and int(a.id, 16) >= 0
    assert a.id != SourceRef("sqlite", "/other.db").id
    assert a.id != SourceRef("fake", "/some/where.db").id
    assert "where" not in a.id


def test_source_error_codes():
    assert SourceError("locked", "busy").code == "locked"
    with pytest.raises(ValueError):
        SourceError("made_up")


def test_to_dict_is_json_friendly():
    s = FakeSource()
    t = TableId("sales", "shipment")
    data = [x.to_dict() for x in s.foreign_keys(t)]
    data += [c.to_dict() for c in s.columns(t)]
    data.append(Sort("a", "desc").to_dict())
    data.append(Filter("a", "eq", 1).to_dict())
    data.append(s.row_count(t, 1.0).to_dict())
    assert json.loads(json.dumps(data))[0]["ref_table"] == {"schema": "sales", "name": "order_line"}
