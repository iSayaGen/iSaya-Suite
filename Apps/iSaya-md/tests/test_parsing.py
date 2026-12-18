"""Front matter subset, headings, links and pointer-only detection. Text in, facts out: no disk."""
from isaya_md import frontmatter, markdown


def fm(text):
    return frontmatter.parse(frontmatter.split_lines(text))


def test_no_block():
    assert fm("# Title\n") == ({}, None, 0)
    assert fm("") == ({}, None, 0)


def test_subset_values():
    props, error, body = fm('---\nkind: note\ntitle: "Quoted: text"\nname: \'it\'\'s\'\ntags: [a, "b, c", 3]\n'
                            "items:\n  - one\n  - 'two'\ncount: 12\ndone: true\nempty:\n---\nbody\n")
    assert error is None and body == 12
    assert props == {"kind": "note", "title": "Quoted: text", "name": "it's", "tags": ["a", "b, c", "3"], "items": ["one", "two"],
                     "count": "12", "done": "true", "empty": ""}


def test_block_list_at_the_left_edge_and_crlf():
    props, error, _ = fm("---\r\ntags:\r\n- a\r\n- b\r\n---\r\n")
    assert error is None and props == {"tags": ["a", "b"]}


def test_comments_and_blank_lines_are_skipped():
    assert fm("---\n# note\n\na: 1\n---\n")[0] == {"a": "1"}


def test_anything_else_stays_raw_under_its_key():
    props, error, _ = fm('---\nmap:\n  a: 1\n  b: 2\ntext: |\n  line one\n  line two\nflow: {a: 1}\nnested: [a, [b]]\n'
                         'open: "no end\nlist: [a, b\nmixed:\n  - a\n  b\nitems:\n  - a: 1\n---\n')
    assert error is None
    assert props == {"map": "  a: 1\n  b: 2", "text": "|\n  line one\n  line two", "flow": "{a: 1}", "nested": "[a, [b]]",
                     "open": '"no end', "list": "[a, b", "mixed": "  - a\n  b", "items": "  - a: 1"}


def test_broken_blocks_give_no_props_and_a_reason():
    for text in ("---\nno key here\n---\n", "---\n- item\n---\n", "---\n  indented: x\n---\n", "---\na: 1\na: 2\n---\n"):
        props, error, body = fm(text)
        assert props == {} and error and body > 0, text
    props, error, body = fm("---\na: 1\nnever closed\n")
    assert props == {} and "closing" in error and body == 0


def test_broken_block_reaches_the_row():
    parsed = markdown.parse("---\nbad line\n---\n# Real title\n", "x")
    assert parsed["props"] == {} and parsed["props_error"] and parsed["title"] == "Real title"
    assert "props_error" not in markdown.parse("---\na: 1\n---\n", "x")


def test_title_is_the_first_h1_else_the_file_name():
    assert markdown.parse("## Two\n# One\n# Later\n", "x")["title"] == "One"
    assert markdown.parse("Under\n===\n", "x")["title"] == "Under"
    assert markdown.parse("no heading\n", "file-name")["title"] == "file-name"
    assert markdown.parse("```\n# in code\n```\n", "file-name")["title"] == "file-name"
    assert markdown.parse("---\ntitle: # no\n---\n", "file-name")["title"] == "file-name"


def test_headings_have_level_text_and_line():
    heads = markdown.parse("---\na: 1\n---\n# One #\n\ntext\n## Two\nThree\n---\n#nope\n", "x")["headings"]
    assert heads == [{"level": 1, "text": "One", "line": 4}, {"level": 2, "text": "Two", "line": 7}, {"level": 2, "text": "Three", "line": 8}]


def links(text):
    return markdown.parse(text, "x")["links"]


def test_wiki_forms():
    found = links("[[name]] [[name|alias]] [[name#heading]] [[name#heading|alias]] [[name.md]]\n")
    assert [(x["target"], x["heading"], x["alias"]) for x in found] == [
        ("name", "", ""), ("name", "", "alias"), ("name", "heading", ""), ("name", "heading", "alias"), ("name.md", "", "")]
    assert all(x["kind"] == "wiki" and x["line"] == 1 for x in found)


def test_escaped_pipe_in_a_table_and_a_same_file_heading():
    assert links(r"| [[name\|alias]] |")[0]["target"] == "name"
    assert links("[[#heading]]\n") == []


def test_relative_links_only():
    found = links('[a](x.md) [b](../y.MD#part) [c](<with space.md>) [d](my%20note.md "title")\n')
    assert [(x["target"], x["heading"]) for x in found] == [("x.md", ""), ("../y.MD", "part"), ("with space.md", ""), ("my note.md", "")]
    assert links("[a](https://example.com/x.md) [b](/abs.md) [c](C:/x.md) [d](x.txt) ![e](x.md) [f](#part)\n") == []


def test_code_is_ignored():
    text = ("`[[inline]]` ``[[two `ticks]]`` \\`[[real]]\\`\n"
            "```\n[[fenced]]\n[a](fenced.md)\n```\n"
            "~~~~ python\n[[tilde]]\n~~~\n[[still code]]\n~~~~\n"
            "    ```\n    [[in a list]]\n    ```\n"
            "> ```\n> [[in a quote]]\n> ```\n"
            "``` inline ``` [[after]]\n[[last]]\n```\n[[open fence]]\n")
    assert [x["target"] for x in links(text)] == ["real", "after", "last"]


def test_front_matter_links_do_not_count():
    assert links("---\nrelated: [[x]]\n---\n[[y]]\n")[0]["target"] == "y"


def test_lines_are_counted_on_every_line_ending():
    assert links("a\r\nb\rc\n[[x]]")[0]["line"] == 4


def hidden(text):
    return markdown.parse(text, "x")["hidden"]


def test_pointer_only():
    assert hidden("@AGENTS.md\n")
    assert hidden("\r\n  @AGENTS.md  \r\n\r\n@docs/more.md\r\n")
    assert not hidden("@AGENTS.md\nAlso real content.\n")
    assert not hidden("# Rules\n")
    assert not hidden("@someone said this\n")
    assert not hidden("")
    assert not hidden("  \n\n")


def test_a_fence_opened_on_a_list_line_does_not_flip_the_rest():
    lines = ["# One", "3. ```", "   # not a heading", "   ```", "## Two", "- ~~~", "  [[nope]]", "  ~~~", "[[real]]"]
    kept = [text for _, text in markdown.outside_fences(lines, 0)]
    assert kept == ["# One", "## Two", "[[real]]"]
