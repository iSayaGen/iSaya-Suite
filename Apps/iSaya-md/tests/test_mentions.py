"""Mentions: paths in inline code that name exactly one listed file. Parsing (text in, spans out) and resolving."""
import pytest

from conftest import write
from isaya_md import markdown

BS = chr(92)  # a backslash, kept out of the literals below


def spans(text):
    return [(m["target"], m["line"]) for m in markdown.parse(text, "t")["mentions"]]


def test_a_plain_span_is_a_mention_with_its_line():
    assert spans("# T\n\nsee `docs/plan.md` here\n") == [("docs/plan.md", 3)]


def test_surrounding_spaces_are_trimmed_and_case_is_free():
    assert spans("`  sub/x.MD  ` and ``  a.md ``") == [("sub/x.MD", 1), ("a.md", 1)]


def test_crlf_files():
    assert spans("# T\r\n`a.md`\r\n`b.md`\r\n") == [("a.md", 2), ("b.md", 3)]


def test_forward_and_back_slashes_are_kept_as_written():
    assert spans(f"`a/b.md` `a{BS}b.md`") == [("a/b.md", 1), (f"a{BS}b.md", 1)]


def test_double_backtick_span():
    assert spans("``x.md``") == [("x.md", 1)]
    assert spans("`` a`b.md ``") == []  # a backtick inside is not a path


def test_escaped_backtick_opens_nothing():
    assert spans(f"{BS}`a.md`") == []


@pytest.mark.parametrize("text", [
    "`docs/*.md`", "`a?.md`", "`<a>.md`", "`a|b.md`", '`"a.md"`', "`https://x.example/a.md`", f"`{BS}{BS}host{BS}share{BS}a.md`",
    "`a.txt`", "`a.md more`", "`" + "d/" * 130 + "a.md`", "[a](a.md)", "a.md",
])
def test_spans_that_are_not_paths(text):
    assert spans(text) == []


def test_fences_are_skipped_but_text_after_them_is_not():
    assert spans("```\n`a.md`\n```\n`b.md`\n") == [("b.md", 4)]


def test_a_span_does_not_cross_lines():
    assert spans("`a\nb.md`") == []


def test_front_matter_is_skipped():
    assert spans("---\nnote: `a.md`\n---\n`b.md`\n") == [("b.md", 4)]


# ---- resolving, on files in a world
def rows(world):
    return {f["rel"] if f["project"] == "alpha" else f"{f['project']}:{f['rel']}": f for f in world.app().index.current().files}


def test_relative_same_folder_subfolder_and_parent(world):
    write(world.alpha / "docs" / "a.md", f"`b.md` `sub{BS}c.md` `sub/c.md` `../top.md` `./b.md`" + chr(10))
    write(world.alpha / "docs" / "b.md")
    write(world.alpha / "docs" / "sub" / "c.md")
    write(world.alpha / "top.md")
    f = rows(world)
    a = f["docs/a.md"]
    assert [m["to"] for m in a["mentions"]] == [f["docs/b.md"]["id"], f["docs/sub/c.md"]["id"], f["docs/sub/c.md"]["id"],
                                                  f["top.md"]["id"], f["docs/b.md"]["id"]]
    assert a["mentions"][0]["target"] == "b.md" and a["mentions"][0]["line"] == 1
    assert f["docs/b.md"]["mentioned_by"] == [a["id"]] and f["top.md"]["mentioned_by"] == [a["id"]]


def test_links_and_backlinks_are_untouched(world):
    write(world.alpha / "a.md", "`b.md`\n")
    write(world.alpha / "b.md")
    f = rows(world)
    assert f["a.md"]["links"] == [] and f["b.md"]["backlinks"] == [] and f["b.md"]["mentioned_by"] == [f["a.md"]["id"]]


def test_absolute_path_and_uppercase_extension(world):
    target = write(world.beta / "deep" / "t.md")
    write(world.alpha / "a.md", f"`{target}` `{str(target)[:-3]}.MD`\n")
    f = rows(world)
    assert [m["to"] for m in f["a.md"]["mentions"]] == [f["beta:deep/t.md"]["id"]] * 2


def test_wiki_rule_for_a_name_with_a_folder_and_a_bare_name(world):
    write(world.beta / "one" / "note.md")
    write(world.beta / "two" / "note.md")
    write(world.alpha / "a.md", "`two/note.md` `note.md` `only-here.md`\n")
    write(world.beta / "x" / "only-here.md")
    f = rows(world)
    mentions = f["a.md"]["mentions"]
    assert [m["target"] for m in mentions] == ["two/note.md", "only-here.md"]  # `note.md` is ambiguous: dropped
    assert mentions[0]["to"] == f["beta:two/note.md"]["id"] and mentions[1]["to"] == f["beta:x/only-here.md"]["id"]


def test_ambiguous_missing_and_glob_are_dropped(world):
    write(world.beta / "README.md")
    write(world.workbench / "README.md")
    write(world.alpha / "a.md", "`README.md` `nope.md` `docs/*.md`\n")
    assert rows(world)["a.md"]["mentions"] == []


def test_same_folder_wins_for_a_name_that_exists_elsewhere(world):
    write(world.alpha / "a.md", "`README.md`\n")
    write(world.alpha / "README.md")
    write(world.beta / "README.md")
    f = rows(world)
    assert f["a.md"]["mentions"][0]["to"] == f["README.md"]["id"]


def test_a_file_never_mentions_itself(world):
    write(world.alpha / "a.md", "`a.md` `./a.md`\n")
    f = rows(world)
    assert f["a.md"]["mentions"] == [] and f["a.md"]["mentioned_by"] == []


def test_a_pair_that_links_and_mentions_each_other(world):
    write(world.alpha / "a.md", "[[b]] and `b.md`\n")
    write(world.alpha / "b.md", "[a](a.md) and `a.md`\n")
    f = rows(world)
    assert f["a.md"]["links"][0]["to"] == f["b.md"]["id"] and f["a.md"]["mentions"][0]["to"] == f["b.md"]["id"]
    assert f["b.md"]["backlinks"] == [f["a.md"]["id"]] and f["b.md"]["mentioned_by"] == [f["a.md"]["id"]]


def test_a_path_in_a_fence_is_no_mention(world):
    write(world.alpha / "a.md", "```\n`b.md`\n```\n")
    write(world.alpha / "b.md")
    assert rows(world)["a.md"]["mentions"] == []


def test_a_removed_target_is_gone_on_the_next_walk(world):
    write(world.alpha / "a.md", "`b.md`\n")
    gone = write(world.alpha / "b.md")
    idx = world.app().index
    assert len(rows(world)["a.md"]["mentions"]) == 1
    gone.unlink()
    new = {f["rel"]: f for f in idx.refresh_now().files}
    assert new["a.md"]["mentions"] == []


def test_a_renamed_target_follows_the_new_name(world):
    write(world.alpha / "a.md", "`b.md`\n")
    old = write(world.alpha / "b.md")
    idx = world.app().index
    assert idx.current().files
    old.rename(world.alpha / "c.md")
    new = {f["rel"]: f for f in idx.refresh_now().files}
    assert new["a.md"]["mentions"] == []


def test_resolving_leaves_the_cached_mentions_alone():
    from isaya_md import links
    from isaya_core.ids import path_key as key
    a, b = r"C:\Work\demo\a.md", r"C:\Work\demo\b.md"
    def mk(path, text):
        return {"id": path[-4], "name": path[-4:], "path": path, "_key": key(path), "source": "project", "project": "p",
                **markdown.parse(text, "x")}
    fa, fb = mk(a, "`b.md`\n"), mk(b, "")
    raw = fa["mentions"]
    links.resolve_all([fa, fb])
    assert "to" not in raw[0] and fa["mentions"][0]["to"] == fb["id"]
