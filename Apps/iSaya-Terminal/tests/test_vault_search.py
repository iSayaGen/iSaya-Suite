r"""`isaya.py vault search`: read-only search of store\raw\ through the provider's safe parser (decision 0010).
Synthetic vault only (tmp folder via ISAYA_VAULT): no test reads the real vault."""
import json
import os
from pathlib import Path

import pytest

from vault_helpers import H, S1, S2, S3, assistant, jl, put_meta, put_raw, tree_hash, user, vault, write  # noqa: F401
import isaya
from isaya_terminal import providers
import transcript
from isaya_terminal import vault_search as vs
from isaya_terminal import vaultlib
from provider import ClaudeCodeProvider

PARSE = vs.parsers(ClaudeCodeProvider(Path("unused"), str))


def tool_lines(query):
    """A tool call whose input, a tool result and a thinking block all contain the query: none may match."""
    return [
        {"type": "assistant", "timestamp": "2026-10-21T10:00:00Z", "message": {"role": "assistant", "model": "m", "content": [
            {"type": "thinking", "thinking": f"thinking about {query}"},
            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": f"echo {query}", "description": "Ran it"}}]}},
        {"type": "user", "timestamp": "2026-10-21T10:00:01Z", "toolUseResult": {"stdout": query},
         "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": f"output {query}"}]}},
    ]


def run(vault, text, **kw):
    return vs.search(vault, text, PARSE, **kw)


def test_finds_prompts_and_replies_case_and_space_insensitive(vault):
    put_raw(vault, S1, f"{S1}.jsonl", jl(user("Please fix the Archive   bug", "2026-10-20T10:00:00Z"),
                                          assistant("The archive bug is fixed.", "2026-10-20T10:05:00Z")))
    put_meta(vault, S1, title="Archive fix")
    rep = run(vault, "ARCHIVE bug")
    assert rep["sessions"] == 1 and rep["turns"] == 2 and rep["searched"] == 1
    h = rep["hits"][0]
    assert h["id"] == S1 and h["title"] == "Archive fix" and h["project"] == "demo" and h["turns"] == 2
    assert h["role"] == "assistant" and h["snippet"] == "The archive bug is fixed."  # the newest matching turn
    assert h["date"] == vs._when("2026-10-20T10:05:00Z").strftime("%Y-%m-%d")


def test_tool_output_thinking_and_subagents_never_match(vault):
    q = "zebracorn"
    put_raw(vault, S1, f"{S1}.jsonl", jl(user("hello", "2026-10-21T09:00:00Z"), *tool_lines(q)))
    put_raw(vault, S1, "subagents/agent-1.jsonl", jl(user(f"subagent prompt {q}", "2026-10-21T09:00:00Z")))
    put_meta(vault, S1)
    assert run(vault, q)["sessions"] == 0
    assert run(vault, "hello")["sessions"] == 1  # the session itself is searched


def test_snippet_is_redacted_before_it_is_cut(vault):
    key = "OPENAI_API_KEY=abc123def456ghi789"
    put_raw(vault, S1, f"{S1}.jsonl", jl(user("x" * 300 + f" my token {key} please check " + "y" * 300, "2026-10-20T10:00:00Z")))
    put_meta(vault, S1)
    h = run(vault, "please check")["hits"][0]
    assert "abc123" not in h["snippet"] and "[redacted]" in h["snippet"] and "please check" in h["snippet"]
    assert len(h["snippet"]) <= vs.SNIPPET + 2 and h["snippet"].startswith("…") and h["snippet"].endswith("…")


def test_project_since_and_limit(vault):
    for sid, cwd, ts in ((S1, r"C:\work\demo", "2026-10-01T10:00:00Z"), (S2, r"C:\work\other", "2026-10-15T10:00:00Z"),
                         (S3, r"C:\work\demo", "2026-11-01T10:00:00Z")):
        put_raw(vault, sid, f"{sid}.jsonl", jl(user(f"deploy the site {sid[:4]}", ts, cwd=cwd, sid=sid)))
        put_meta(vault, sid, cwd=cwd, last_ts=ts)
    rep = run(vault, "deploy")
    assert [h["id"] for h in rep["hits"]] == [S3, S2, S1]  # newest first
    assert [h["id"] for h in run(vault, "deploy", project="DEMO")["hits"]] == [S3, S1]
    assert [h["id"] for h in run(vault, "deploy", since="2026-10-10")["hits"]] == [S3, S2]
    rep = run(vault, "deploy", limit=1)
    assert [h["id"] for h in rep["hits"]] == [S3] and rep["sessions"] == 3
    with pytest.raises(ValueError):
        run(vault, "deploy", since="10/10/2026")
    with pytest.raises(ValueError):
        run(vault, "   ")


def test_duplicate_copies_count_once_and_forgotten_sessions_are_skipped(vault):
    lines = jl(user("unique phrase here", "2026-10-20T10:00:00Z"))
    put_raw(vault, S1, f"{S1}.jsonl", lines)
    put_raw(vault, S1, f"{S1}.20261020T110000Z.jsonl", lines)  # an older version kept by the copier
    put_raw(vault, S1, f"{S1}.dup-1234abcd.jsonl", lines)
    put_meta(vault, S1)
    put_raw(vault, S2, f"{S2}.jsonl", jl(user("unique phrase here", "2026-10-20T10:00:00Z", sid=S2)))
    put_meta(vault, S2)
    write(Path(vault) / "store" / "meta" / "tombstones.json",
          json.dumps({"version": 1, "forgotten": [{"harness": H, "id": S2, "ts": "2026-10-29T00:00:00Z"}]}))
    rep = run(vault, "unique phrase")
    assert rep["sessions"] == 1 and rep["turns"] == 1 and rep["hits"][0]["id"] == S1
    write(Path(vault) / "store" / "meta" / "tombstones.json", b"{broken")
    with pytest.raises(ValueError):  # never search as if nothing was forgotten
        run(vault, "unique phrase")


def test_non_ascii_text_and_a_session_without_metadata(vault):
    put_raw(vault, S1, f"{S1}.jsonl", jl(user("Das Café öffnet um acht", "2026-10-20T10:00:00Z")))
    h = run(vault, "CAFÉ ÖFFNET")["hits"][0]
    assert h["id"] == S1 and h["title"] == "(no title)" and h["project"] == "no project"


def test_long_windows_paths(vault):
    sid = "e" * 120
    folder = Path(vault) / "store" / "raw" / H / sid
    os.makedirs(vaultlib.lp(str(folder)), exist_ok=True)
    name = sid + ".dup-" + "f" * 100 + ".jsonl"
    assert len(str(folder / name)) > 260
    with open(vaultlib.lp(str(folder / name)), "wb") as f:
        f.write(jl(user("far away words", "2026-10-20T10:00:00Z", sid=sid)))
    assert run(vault, "far away")["hits"][0]["id"] == sid


def test_cli_is_compact_and_writes_nothing(vault, capsys):
    for i in range(15):
        sid = f"{i:04d}aaaa-0000-4000-8000-00000000000a"
        put_raw(vault, sid, f"{sid}.jsonl", jl(user(f"needle number {i} " + "z" * 500, f"2026-10-{i + 1:02d}T10:00:00Z", sid=sid)))
        put_meta(vault, sid, last_ts=f"2026-10-{i + 1:02d}T10:00:00Z", title=f"Task {i}")
    before = tree_hash(vault)
    assert isaya.main(["vault", "search", "Needle"]) == 0
    out = capsys.readouterr().out
    assert tree_hash(vault) == before  # read-only
    lines = out.splitlines()
    assert len(lines) == 2 * 10 + 1 and all(len(ln) < 260 for ln in lines)
    assert lines[0].startswith("2026-10-15  demo  \"Task 14\"  0014aaaa") and lines[1].startswith("    you: needle number 14")
    assert lines[-1] == "15 matching turns in 15 sessions; showing the newest 10 (--limit N for more)."
    assert isaya.main(["vault", "search", "needle", "--limit", "2", "--since", "2026-10-14", "--project", "demo"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == "2 matching turns in 2 sessions in project demo since 2026-10-14."
    assert isaya.main(["vault", "search", "no such words"]) == 0
    assert capsys.readouterr().out.startswith('No matches for "no such words" (15 sessions searched).')
    assert tree_hash(vault) == before


def test_cli_says_when_the_vault_is_off_and_creates_nothing(tmp_path, monkeypatch, capsys):
    from isaya_terminal import paths
    monkeypatch.delenv("ISAYA_VAULT", raising=False)
    monkeypatch.setattr(paths, "DATA", tmp_path / "no-such-data")
    assert isaya.main(["vault", "search", "x"]) == 1
    assert capsys.readouterr().out.startswith("Vault off")
    missing = tmp_path / "not-made-yet"
    monkeypatch.setenv("ISAYA_VAULT", str(missing))
    assert isaya.main(["vault", "search", "x"]) == 1
    assert "nothing to search" in capsys.readouterr().out and not missing.exists()  # search never creates the vault


def test_cli_usage_errors():
    for argv in (["vault", "search"], ["vault", "search", "x", "--limit", "0"]):
        with pytest.raises(SystemExit):
            isaya.main(argv)


def test_parsers_follow_the_provider(tmp_path):
    assert providers.NullProvider().parse_transcript(tmp_path / "x.jsonl") == []
    f = write(tmp_path / "t.jsonl", jl(user("Hello there", "2026-10-20T10:00:00Z")))
    p = ClaudeCodeProvider(tmp_path, str)
    assert "vault" in p.capabilities and p.parse_transcript(f)[0]["text"] == "Hello there"
    pf = vs.parsers(p)
    assert pf(H) == p.parse_transcript and pf("other-harness")(f) == []
    assert transcript.parse(f) == p.parse_transcript(f)


# ---------- the redactor (carried over from the retired renderer's tests) ----------
FAKE_SK = "sk-ant-" + "api03-FAKEFAKEFAKEFAKE1234567890"  # built from pieces: keeps push protection quiet


@pytest.mark.parametrize("raw, gone", [
    (f"key {FAKE_SK} end", FAKE_SK),
    ("ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8", "ghp_A1b2"),
    ("github_pat_11ABCDEFG0123456789_abcdefghijklmnop", "github_pat_11"),
    ("aws AKIAABCDEFGHIJKLMNOP here", "AKIAABCDEFGHIJKLMNOP"),
    ("OPENAI_API_KEY=abc123def456", "abc123def456"),
    ("db_password = 'hunter2hunter2'", "hunter2"),
    ('$env:MY_TOKEN="tok-value-1"', "tok-value-1"),
    ("SECRET=x", "SECRET=x"),
    ("curl -H 'Authorization: Bearer abcdefghijklmnop1234'", "abcdefghijklmnop1234"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nAAAA\n-----END RSA PRIVATE KEY-----", "MIIEow"),
    ("-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC\n(cut off)", "b3BlbnNzaC"),
])
def test_redactor(raw, gone):
    out = vs.redact(raw)
    assert gone not in out and "[redacted]" in out


def test_redactor_keeps_ordinary_text():
    for s in ("Use sk-learn later", "a == b", "the AKIA prefix", "Bearer of news", "task-list", "x = 1"):
        assert vs.redact(s) == s
