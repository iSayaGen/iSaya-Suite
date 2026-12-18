"""Checks for adapters/claude_code/sidebar.py: the Claude desktop app's sidebar groups, read-only, fail-soft.
Everything is synthetic (made-up ids in a tmp folder); the real %APPDATA%\\Claude is never touched."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "adapters" / "claude_code"))
import sidebar  # noqa: E402

A, B = "aaaa1111-0000-0000-0000-000000000001", "bbbb2222-0000-0000-0000-000000000002"
S1, S2, S3 = "11111111-aaaa-bbbb-cccc-000000000001", "22222222-aaaa-bbbb-cccc-000000000002", "33333333-aaaa-bbbb-cccc-000000000003"


def make_app(root, scopes, sessions):
    """scopes: the dframe-group-scopes value; sessions: {(account, org, local id): file content (dict, or str for raw text)}."""
    (root / "claude_desktop_config.json").write_text(json.dumps({"preferences": {"epitaxyPrefs": {"dframe-group-scopes": scopes}}}), encoding="utf-8")
    for (acc, org, lid), data in sessions.items():
        d = root / "claude-code-sessions" / acc / org
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{lid}.json").write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return root


SCOPES = {
    "acc1/org1": {"groups": [{"id": "cg-1", "name": "Customize Claude"}], "order": [],
                  "assignments": {"code:local_one": "cg-1", "chat:local_two": "cg-1", "code:local_ghost": "cg-1", "code:local_two": "cg-gone"}},
    "acc2/org2": {"groups": [{"id": "cg-9", "name": "Music"}], "assignments": {"code:local_three": "cg-9"}},
}


def test_two_scopes_merge_and_assignments_map_to_cli_ids(tmp_path):
    app = make_app(tmp_path, SCOPES, {
        ("acc1", "org1", "local_one"): {"cliSessionId": S1},
        ("acc1", "org1", "local_two"): {"cliSessionId": S2},  # only a chat: assignment and an unknown group: not mapped
        ("acc2", "org2", "local_three"): {"cliSessionId": S3},
    })
    assert sidebar.read_groups(app) == {S1: "Customize Claude", S3: "Music"}


def test_missing_session_file_or_cli_id_is_skipped(tmp_path):
    app = make_app(tmp_path, SCOPES, {("acc1", "org1", "local_one"): {"title": "no cli id"}})  # local_ghost has no file at all
    assert sidebar.read_groups(app) == {}


def test_one_broken_session_file_does_not_break_the_others(tmp_path):
    app = make_app(tmp_path, SCOPES, {
        ("acc1", "org1", "local_one"): "{not json",
        ("acc2", "org2", "local_three"): {"cliSessionId": S3},
    })
    assert sidebar.read_groups(app) == {S3: "Music"}


def test_broken_or_missing_config_gives_nothing(tmp_path):
    assert sidebar.read_groups(tmp_path) == {}  # no file
    assert sidebar.read_groups(tmp_path / "nope") == {}  # no folder
    assert sidebar.read_groups(None) == {}
    (tmp_path / "claude_desktop_config.json").write_text("{broken", encoding="utf-8")
    assert sidebar.read_groups(tmp_path) == {}


def test_missing_key_path_or_odd_types_give_nothing(tmp_path):
    cfg = tmp_path / "claude_desktop_config.json"
    for data in ({}, {"preferences": {}}, {"preferences": {"epitaxyPrefs": {}}}, [1, 2],
                 {"preferences": {"epitaxyPrefs": {"dframe-group-scopes": [1]}}},
                 {"preferences": {"epitaxyPrefs": {"dframe-group-scopes": {"a/b": {"groups": 5, "assignments": [1]}}}}},
                 {"preferences": {"epitaxyPrefs": {"dframe-group-scopes": {"a/b": {"groups": [7, {"id": "x"}], "assignments": {"code:local_one": "x"}}}}}}):
        cfg.write_text(json.dumps(data), encoding="utf-8")
        assert sidebar.read_groups(tmp_path) == {}
