"""What the file list needs to know about one Markdown text: props, title, headings, raw links, pointer-only.

Not a renderer: the page has its own parser. Code fences and inline code are skipped here, so a link shown as an example
in a code block is not a link.
"""
import re
from urllib.parse import unquote

from . import frontmatter

FENCE = re.compile(r"[ \t>]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+[ \t>]*)*(`{3,}|~{3,})(.*)")  # a fence may open on a list line
ATX = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*")
CLOSING_HASHES = re.compile(r"(?:^|[ \t]+)#+$")
SETEXT = re.compile(r" {0,3}(=+|-+)[ \t]*")
BACKTICKS = re.compile(r"`+")
POINTER = re.compile(r"\s*@\S+\s*")
WIKI = re.compile(r"\[\[([^\[\]]+?)\]\]")
MD_LINK = re.compile(r"""(?<!!)\[[^\]]*\]\(\s*(<[^>]+>|[^)\s]+)(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)""")
SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")


def pointer_only(lines):
    """True when every non-blank line is an `@` import. An empty file points at nothing, so it is not pointer-only."""
    full = [x for x in lines if x.strip()]
    return bool(full) and all(POINTER.fullmatch(x) for x in full)


def outside_fences(lines, first):
    """(line number, text) for each line outside code fences, from index `first`. An open fence runs to the end."""
    fence = None
    for n in range(first, len(lines)):
        m = FENCE.fullmatch(lines[n])
        if fence:
            if m and m[1][0] == fence[0] and len(m[1]) >= len(fence) and not m[2].strip():
                fence = None
            continue
        if m and not (m[1][0] == "`" and "`" in m[2]):
            fence = m[1]
            continue
        yield n + 1, lines[n]


def _code_spans(line):
    """[(start, end, inner start, inner end)] of the inline code spans on one line. A span ends at the next run of exactly
    as many backticks; a run after an odd number of backslashes opens nothing."""
    runs = list(BACKTICKS.finditer(line))
    spans = []
    i = 0
    while i < len(runs):
        start = runs[i]
        slashes = len(line[:start.start()]) - len(line[:start.start()].rstrip("\\"))
        close = None if slashes % 2 else next((j for j in range(i + 1, len(runs)) if len(runs[j][0]) == len(start[0])), None)
        if close is None:
            i += 1
            continue
        spans.append((start.start(), runs[close].end(), start.end(), runs[close].start()))
        i = close + 1
    return spans


def mask_inline_code(line):
    """The line with inline code blanked out. A code span ends at the next run of exactly as many backticks."""
    for start, end, _, _ in _code_spans(line):
        line = line[:start] + " " * (end - start) + line[end:]
    return line


MENTION_BAD = re.compile(r'[*?<>|"`]|://')
MENTION_MAX = 260


def raw_mentions(rows):
    """Every path in inline code that could name a listed file: a single-line span ending in .md. {target, line}, target
    being the span text trimmed. Whether it names exactly one listed file is decided later (links.resolve_all)."""
    found = []
    for n, line in rows:
        for _, _, a, b in _code_spans(line):
            text = line[a:b].strip()
            if (text.lower().endswith(".md") and len(text) <= MENTION_MAX and not MENTION_BAD.search(text)
                    and not text.startswith("\\\\")):
                found.append({"target": text, "line": n})
    return found


def headings(rows):
    """[{level, text, line}] from (line number, text) rows. Both ATX (`# x`) and underlined headings count."""
    found, previous = [], None  # previous: the row just before, while it could be an underlined heading's text
    for n, line in rows:
        atx = ATX.fullmatch(line)
        if atx:
            text = CLOSING_HASHES.sub("", atx[2] or "").strip()
            if text:
                found.append({"level": len(atx[1]), "text": text, "line": n})
            previous = None
            continue
        under = SETEXT.fullmatch(line)
        if under and previous and previous[0] == n - 1:
            found.append({"level": 1 if under[1][0] == "=" else 2, "text": previous[1].strip(), "line": previous[0]})
            previous = None
            continue
        previous = (n, line) if line.strip() else None
    return found


def _wiki(inner, n):
    """One [[name|alias]] or [[name#heading]] as a raw link; None for a link to a heading in the same file."""
    target, _, alias = inner.partition("|")
    name, _, heading = target.rstrip("\\").partition("#")  # in a table the pipe is written \|
    name = name.strip()
    if not name:
        return None
    return {"kind": "wiki", "target": name, "heading": heading.strip(), "alias": alias.strip(), "line": n}


def _md(raw, n):
    """One relative [text](x.md) link as a raw link; None for anything else (web links, absolute paths, other files)."""
    raw = raw[1:-1] if raw.startswith("<") else raw
    target, _, heading = raw.partition("#")
    target = unquote(target)
    if not target.lower().endswith(".md") or SCHEME.match(target) or target[0] in "/\\":
        return None
    return {"kind": "md", "target": target, "heading": unquote(heading), "alias": "", "line": n}


def raw_links(rows):
    """Every link in these (line number, text) rows, with inline code left out."""
    found = []
    for n, line in rows:
        line = mask_inline_code(line)
        hits = [(m.start(), _wiki(m[1], n)) for m in WIKI.finditer(line)]
        hits += [(m.start(), _md(m[1], n)) for m in MD_LINK.finditer(line)]
        found += [link for _, link in sorted(hits, key=lambda h: h[0]) if link]
    return found


def parse(text, fallback_title):
    """The parsed facts of one text. Keys: props, props_error (only when broken), title, headings, links, mentions, hidden."""
    lines = frontmatter.split_lines(text)
    props, error, body = frontmatter.parse(lines)
    rows = list(outside_fences(lines, body))
    heads = headings(rows)
    parsed = {"props": props, "title": next((h["text"] for h in heads if h["level"] == 1), fallback_title),
              "headings": heads, "links": raw_links(rows),
              "mentions": raw_mentions(rows), "hidden": pointer_only(lines)}
    if error:
        parsed["props_error"] = error
    return parsed
