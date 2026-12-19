"""The Markdown files Claude Code takes its instructions from, for a person who wants to read or change them.

  files(claude)   {the file: it belongs to Claude Code's folder?}: CLAUDE.md there, every .md it takes in with @path (and theirs in turn),
                  and the rules, agents, commands and skills in that folder
Only names the files; CLAUDE.md and what it takes in are read to find the next ones. Never raises, never writes.
"""
import os
import re
from pathlib import Path

IMPORT = re.compile(r"(?:^|\s)@([^\s`]+\.md)\b", re.I)
CODE = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`", re.S)  # an @path inside code is text, not an import
DEPTH = 5  # how far Claude Code follows imports
OWN = ("rules/**/*.md", "agents/*.md", "commands/**/*.md", "skills/*/SKILL.md")


def _imports(file):
    try:
        text = CODE.sub("", file.read_text(encoding="utf-8-sig", errors="replace"))
    except OSError:
        return []
    out = []
    for name in IMPORT.findall(text):
        p = Path(os.path.expanduser(name))
        out.append(Path(os.path.normpath(p if p.is_absolute() else file.parent / p)))
    return out


def files(claude):
    if not claude:
        return {}
    claude = Path(claude)
    found, now = {}, [claude / "CLAUDE.md"]
    for _ in range(DEPTH + 1):
        now = [f for f in now if f not in found and f.is_file()]
        found.update((f, claude in f.parents) for f in now)
        now = [x for f in now for x in _imports(f)]
    for pattern in OWN:
        try:
            found.update((f, True) for f in sorted(claude.glob(pattern)) if f.is_file())
        except OSError:
            continue
    return found
