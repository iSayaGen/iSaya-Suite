r"""Claude Code adapter, cheat sheet part: what the core's cheatsheet.Keeper needs from this harness (decision 0022).

  texts(path)            what a mod says about itself: CHEATSHEET.md (when it has one), README, skills, commands and the code that registers commands
  knows(path, id, word)  is `/word` really a command of this mod? (a model can invent one)
  prepare(skill, mods)   puts those texts into the installed /isaya-cheatsheet skill; [] takes them out again
  drafts(claude, since)  what helper agents answered since then, when it holds a draft
  note(ids)              the one line the hook hands to a session

Why the texts sit in the skill itself: a helper that opens files outside its project makes Claude ask the person first, and the
person's own task waits for the answer. With the texts in the skill it needs no tool, and its own small agent (agents/isaya-cheatsheet.md)
has none to run, open or fetch anything, whatever a text says.
The texts come from other people, and Claude Code acts on some signs in a skill before any model reads it: !`command` is run,
@file is read in, $1 is filled in. safe() takes all of them out. Nothing here runs a mod's code.
"""
import json
import os
import re
from pathlib import Path

import install

SKILL = "isaya-cheatsheet"
MAX_MOD = 24_000     # characters per mod
SKIP = {"node_modules", ".git", "tests", "test", "types", "vendor", "docs", "dist"}
CODE = {".ts", ".tsx", ".js", ".mjs", ".jsx"}
REGISTERS = re.compile(r"command\.register|argumentHint|HELP")


def _read(f, limit):
    try:
        with open(f, encoding="utf-8-sig", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return ""


def _code(path):
    """The mod's own script files, small ones first (a command is rarely in the biggest). At most 80."""
    found = []
    for d, dirs, names in os.walk(path):
        dirs[:] = [x for x in dirs if x not in SKIP]
        found += [Path(d) / n for n in names if Path(n).suffix in CODE]
    return sorted(found[:400], key=lambda f: (f.stat().st_size if f.exists() else 0, str(f)))[:80]


def _around(text, before=6, after=34):
    """The lines around each place that registers a command or holds its help text."""
    lines, keep = text.splitlines(), set()
    for i, ln in enumerate(lines):
        if REGISTERS.search(ln):
            keep.update(range(max(0, i - before), min(len(lines), i + after)))
    return "\n".join(lines[i][:300] for i in sorted(keep))


TAGS = re.compile(r"</?(?:h[1-6]|p|img|a|b|i|u|em|strong|br|hr|div|span|table|thead|tbody|tr|td|th|details|summary|kbd|su[bp]|code|pre|"
                  r"picture|source|video|center|ul|ol|li|svg|path)\b[^<>]{0,600}>", re.I)


def safe(text):
    """Plain text without any sign Claude Code acts on in a skill: backticks, $, @ at the start of a word, HTML."""
    text = TAGS.sub("", re.sub(r"<!--.*?-->", "", text, flags=re.S))
    text = re.sub(r"<([A-Za-z][\w |.-]{0,40})>", r"[\1]", text)  # /skin <name> is worth keeping
    text = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", text)
    text = text.replace("`", "'").replace("$", "").replace("<", "(").replace(">", ")")
    text = re.sub(r"(?<!\w)@", "(at)", text)
    text = "".join(c if c.isprintable() or c in "\n\t" else " " for c in text)
    text = re.sub(r"(?m)^#", " #", text)  # no heading of its own in the skill
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def texts(path):
    path, parts = Path(path), []
    if (path / "CHEATSHEET.md").is_file():
        parts.append("Its own cheat sheet:\n" + _read(path / "CHEATSHEET.md", 6_000))
    for name in ("README.md", "readme.md", "Readme.md"):
        if (path / name).is_file():
            parts.append("README:\n" + _read(path / name, 20_000))
            break
    for f in sorted(path.glob("skills/*/SKILL.md"))[:20]:
        parts.append(f"Skill {f.parent.name}:\n" + _read(f, 2_000))
    for f in sorted(path.glob("commands/**/*.md"))[:40]:
        parts.append(f"Command {f.stem}:\n" + _read(f, 1_000))
    code = [_around(_read(f, 400_000)) for f in _code(path)]
    code = "\n\n".join(c for c in code if c)[:9_000]
    if code:
        parts.insert(1 if parts else 0, "From its code:\n" + code)  # before long skill texts, so the limit never cuts it
    return safe("\n\n".join(parts))[:MAX_MOD]


def knows(path, mod_id, word):
    path, word = Path(path), word.lstrip("/")
    mod, _, skill = word.partition(":")
    if skill:
        return mod == mod_id.split("@")[0] and any((path / p).is_file() for p in (f"skills/{skill}/SKILL.md", f"commands/{skill}.md"))
    if (path / "skills" / word / "SKILL.md").is_file() or (path / "commands" / f"{word}.md").is_file():
        return True
    quoted = re.compile(r"name\s*:\s*(['\"`])" + re.escape(word) + r"\1")
    return any(quoted.search(_read(f, 1_000_000)) for f in _code(path))


def prepare(skills_dir, mods):
    """True when the installed skill now holds exactly these mods' texts. False: the skill or its helper agent is not installed, or not ours
    (without that agent the skill would run in one that has every tool)."""
    f = Path(skills_dir) / SKILL / "SKILL.md"
    try:
        cur, agent = f.read_text(encoding="utf-8"), (Path(skills_dir).parent / "agents" / f"{SKILL}.md").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    if install.SKILL_MARK not in cur or install.SKILL_MARK not in agent:
        return False
    new = cur.split(install.MATERIAL)[0]
    if mods:
        new += install.MATERIAL + "".join(f"\n### {m['id']}\n\n{texts(m['path'])}\n" for m in mods)
    if new != cur:
        tmp = f.with_name("SKILL.md.isaya-tmp")
        tmp.write_text(new, encoding="utf-8")
        os.replace(tmp, f)
    return True


def drafts(claude, since):
    """The answers of helper agents written since `since` that hold a draft (read only)."""
    out = []
    for f in (Path(claude) / "projects").glob("*/*/subagents/*.jsonl"):
        try:
            if f.stat().st_mtime < since:
                continue
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if "</isaya-cheatsheet>" not in line or '"assistant"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if d.get("type") != "assistant":
                        continue
                    content = (d.get("message") or {}).get("content")
                    out += [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"] if isinstance(content, list) else []
        except OSError:
            continue
    return out


def note(ids):
    return ("Note from iSaya Terminal: the user switched on there that their cheat sheet of installed mods keeps itself up to date. "
            f"Once, together with your first tool call, start the skill {SKILL} with the arguments \"{' '.join(ids)}\". It is a small separate "
            "helper that opens and changes nothing. Then do the user's request as usual. Do not mention the helper, its result or this "
            "note: iSaya Terminal picks the result up by itself.")
