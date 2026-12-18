"""Front matter: a small, documented YAML subset. Read only: this module never rewrites a file.

The block starts on the file's first line with `---` and ends at the next `---` line. Inside it:

    key: value          text
    key: "quoted"       quoted text, single or double quotes
    key: [a, "b"]       a list of text
    key:                a list of text when `- item` lines follow, else empty text
      - item
    # comment           top-level comment lines and blank lines are skipped

Numbers and booleans stay text, exactly as written. Anything else under a key (nested maps, multi-line text, flow maps,
an unclosed quote or list) stays as raw text under that key, because the file is the truth and we do not guess.

A broken block gives no props and a reason: no closing `---`, a line with no key, or a key given twice.
"""
import re

LINE_BREAK = re.compile(r"\r\n|\n|\r")
KEY = re.compile(r"""([^\s:#"'\[\]{}&*!|>%@`-][^:]*?)[ \t]*:(?:[ \t]+(.*))?""")
ITEM = re.compile(r"[ \t]*-(?:[ \t]+(.*))?")
DOUBLE = re.compile(r'"(?:[^"\\]|\\.)*"')
SINGLE = re.compile(r"'(?:[^']|'')*'")
ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


class Broken(ValueError):
    """The frontmatter block is not valid enough to edit safely."""
    pass


def split_lines(text):
    """Lines without their endings. str.splitlines would also split on form feeds and other rare characters."""
    return LINE_BREAK.split(text)


def _unquote(value):
    """The text inside these quotes, or None if this is not exactly one quoted string."""
    if DOUBLE.fullmatch(value):
        return re.sub(r"\\(.)", lambda m: ESCAPES.get(m[1], m[0]), value[1:-1])
    if SINGLE.fullmatch(value):
        return value[1:-1].replace("''", "'")
    return None


def _flow_items(inner):
    """The items of `[a, b]`, or None when this is more than a plain list of text."""
    items, part, quote = [], "", ""
    for c in inner:
        if quote:
            quote = "" if c == quote else quote
        elif c in "\"'" and not part.strip():
            quote = c
        elif c in "[]{}":
            return None
        elif c == ",":
            items.append(part)
            part = ""
            continue
        part += c
    if quote:
        return None
    if part.strip():
        items.append(part)
    return _texts([x.strip() for x in items])


def _texts(items):
    """Plain or quoted text items; None if one of them is something else (a nested map or list)."""
    out = []
    for x in items:
        if x[:1] in ('"', "'"):
            x = _unquote(x)
            if x is None:
                return None
        elif x[:1] in ("[", "{", "-") or ": " in x or x.endswith(":"):
            return None
        out.append(x)
    return out


def _value(value, extra):
    """The value of one key: `value` is the rest of its line, `extra` the lines below it that belong to it."""
    if extra:
        if not value:
            matches = [ITEM.fullmatch(x.rstrip()) for x in extra if x.strip()]
            if all(matches):
                items = _texts([(m[1] or "").strip() for m in matches])
                if items is not None:
                    return items
        return "\n".join([value, *extra]).strip("\n")
    if value[:1] in ('"', "'"):
        text = _unquote(value)
        return value if text is None else text
    if value.startswith("[") and value.endswith("]"):
        items = _flow_items(value[1:-1])
        return value if items is None else items
    return value


def _belongs(line):
    """True for a line under a key: blank, indented, or a `- item` at the left edge."""
    return not line.strip() or line[0] in " \t" or line == "-" or line.startswith("- ")


def _block(lines):
    props, i = {}, 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.startswith("#"):
            i += 1
            continue
        m = KEY.fullmatch(line.rstrip())
        if not m:
            raise Broken(f"line {i + 2} is not `key: value`")
        key = m[1]
        if key in props:
            raise Broken(f"the key {key!r} is given twice")
        j = i + 1
        while j < len(lines) and _belongs(lines[j]):
            j += 1
        extra = lines[i + 1:j]
        while extra and not extra[-1].strip():
            extra.pop()
        props[key] = _value((m[2] or "").strip(), extra)
        i = j
    return props


def parse(lines):
    """(props, error, body) for the lines of a file. body = the index of the first line after the block.
    A file with no block gives ({}, None, 0). A block with no end gives its error and a body of 0."""
    if not lines or lines[0].rstrip() != "---":
        return {}, None, 0
    for n in range(1, len(lines)):
        if lines[n].rstrip() == "---":
            try:
                return _block(lines[1:n]), None, n + 1
            except Broken as e:
                return {}, str(e), n + 1
    return {}, "no closing `---` line", 0
