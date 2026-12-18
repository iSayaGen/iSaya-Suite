r"""Vault core (harness-independent): search the raw copies in store\raw\ (decision 0010). Read-only: no index, no writes.

  search(vault, text, parse_for, project=None, since=None, limit=10, reg=None, hints=None) -> report
      {"hits": [hit], "sessions": sessions that matched, "turns": matching turns, "searched": sessions read, "errors": []}
      hit = {"date", "project", "title", "harness", "id", "role", "snippet", "turns"}: one per session, its newest
      matching turn, newest sessions first, at most `limit`.
  parsers(provider) -> parse_for(harness) -> parse(path) -> turns     the provider's own transcript parser
  redact(text)       API keys, tokens, NAME=secret values, Bearer tokens and private-key blocks -> [redacted]

Only what the provider's parser gives as "user" and "assistant" turns is searched: the prompts a person typed and the
assistant's prose. Tool output, file contents and subagent transcripts never are (Claude Code: transcript.py's whitelist).
Matching is case-insensitive and treats any run of whitespace as one space. Forgotten sessions are skipped.
The project comes from the dashboard's grouping decision, looked up only (nothing is registered), with the cwd that
harness.json recorded: the live event log and local.json's session_cwd remap are not read.
"""
import os
import re
from datetime import datetime, timezone

from . import grouping
from . import vault_forget
from .vaultlib import lp

SNIPPET = 160  # characters around the match
SAFE_ID = grouping.SAFE_ID

# ---------- redaction (carried over from the retired renderer, same patterns) ----------
SECRETS = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.S), "[redacted]"),
    (re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{10,}"), "[redacted]"),
    (re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,})"), "[redacted]"),
    (re.compile(r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])"), "[redacted]"),
    (re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [redacted]"),
    (re.compile(r"(?i)\b([A-Za-z0-9_.-]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|API)[A-Za-z0-9_.-]*)(\s*)=(?!=)(\s*)"
                r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s\"'`]+)"), r"\1\2=\3[redacted]"),
]


def redact(text):
    """Text with API keys, tokens, NAME=secret values, Bearer tokens and private-key blocks replaced by [redacted]."""
    text = text if isinstance(text, str) else ""
    for rx, repl in SECRETS:
        text = rx.sub(repl, text)
    return text


# ---------- parsers ----------
def _nothing(path):
    return []


def parsers(provider):
    """parse_for(harness): the provider's transcript parser for its own harness, else a parser that gives no turns."""
    fn = getattr(provider, "parse_transcript", None)

    def parse_for(harness):
        return fn if fn and harness == getattr(provider, "name", None) else _nothing
    return parse_for


# ---------- helpers ----------
def _flat(text):
    return " ".join(str(text or "").split())


def _when(ts):
    """A timestamp as a local datetime, or None."""
    try:
        d = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone()
    except (ValueError, TypeError):
        return None


def _newer(a, b):
    """a is a later time than b (a time beats no time; ties keep the first one found)."""
    return a is not None and (b is None or a > b)


def _prefilter(needle):
    """Bytes that must appear in a raw file for it to possibly match (lowercase ASCII), or None when the raw bytes
    cannot tell (non-ASCII, quotes, backslashes: JSON may escape them). The longest word of the needle."""
    word = max(needle.split(" "), key=len)
    if len(word) < 3 or not word.isascii() or any(c in word for c in '"\\') or any(ord(c) < 32 for c in word):
        return None
    return word.lower().encode("ascii")


def _files(folder):
    """The session's own transcripts: every *.jsonl directly in its raw folder (main, .dup- and older versions).
    Subfolders (subagents, memory snapshots) are not searched."""
    try:
        return sorted(e.path for e in os.scandir(lp(folder)) if e.is_file() and e.name.endswith(".jsonl"))
    except OSError:
        return []


def _may_match(path, word):
    if word is None:
        return True
    try:
        with open(path, "rb") as f:
            return word in f.read().lower()
    except OSError:
        return False


def snippet(text, needle, width=SNIPPET):
    """One line around the first match, redacted before it is cut (a cut could split a secret the patterns would miss)."""
    flat = _flat(redact(text))
    at = flat.lower().find(needle.lower())
    if at < 0:  # the match was inside something redacted
        at = 0
    start = max(0, at - width // 3)
    end = min(len(flat), start + width)
    start = max(0, end - width)
    return ("…" if start else "") + flat[start:end] + ("…" if end < len(flat) else "")


# ---------- the search ----------
def search(vault, text, parse_for, project=None, since=None, limit=10, reg=None, hints=None):
    """See the module docstring. Raises ValueError for an empty search text or a bad --since date, and when
    tombstones.json is unreadable (a forgotten session could otherwise show up)."""
    needle = _flat(text)
    if not needle:
        raise ValueError("the search text is empty")
    key = needle.lower()  # lower(), not casefold(): the raw-bytes prefilter must agree with it
    since_d = None
    if since:
        try:
            since_d = datetime.strptime(since, "%Y-%m-%d").date()
        except ValueError:
            raise ValueError(f"--since needs a date like 2026-11-01 (got {since})") from None
    limit = max(1, int(limit))
    forgotten = vault_forget.read_tombstones(vault)
    errors = []
    metas = grouping.harness_metas(vault, None, lambda k, msg: errors.append(msg), forgotten)
    allg = grouping.compute({}, {}, metas, reg, {}, hints=hints, register=False) if metas else {}
    word = _prefilter(needle)
    raw = os.path.join(os.fspath(vault), "store", "raw")
    try:
        harnesses = sorted(e.name for e in os.scandir(lp(raw)) if e.is_dir() and SAFE_ID.fullmatch(e.name))
    except OSError:
        harnesses = []
    hits, turns, searched = [], 0, 0
    for harness in harnesses:
        try:
            sids = sorted(e.name for e in os.scandir(lp(os.path.join(raw, harness))) if e.is_dir() and SAFE_ID.fullmatch(e.name))
        except OSError:
            continue
        parse = parse_for(harness)
        for sid in sids:
            if (harness, sid) in forgotten:
                continue
            meta = metas.get((harness, sid)) or {}
            proj = (allg.get(sid) or {}).get("project")
            if project and grouping.gkey(proj or "") != grouping.gkey(project):
                continue
            last = _when(meta.get("last_ts"))
            if since_d and last and last.date() < since_d:  # the whole session is older: not even read
                continue
            searched += 1
            seen, best, n = set(), None, 0
            for path in _files(os.path.join(raw, harness, sid)):
                if not _may_match(path, word):
                    continue
                try:
                    found = parse(path) or []
                except Exception as e:
                    errors.append(f"{harness}/{sid[:8]}: {os.path.basename(path)} unreadable ({e.__class__.__name__})")
                    continue
                for t in found:
                    if not isinstance(t, dict) or t.get("role") not in ("user", "assistant"):
                        continue
                    body = _flat(t.get("text"))
                    if key not in body.lower() or (t["role"], body) in seen:
                        continue
                    when = _when(t.get("ts")) or last
                    if since_d and when and when.date() < since_d:
                        continue
                    seen.add((t["role"], body))
                    n += 1
                    if best is None or _newer(when, best[0]):  # the newest matching turn speaks for the session
                        best = (when, t)
            if n:
                turns += n
                when, t = best
                hits.append({"date": when.strftime("%Y-%m-%d") if when else "????-??-??", "when": when,
                             "project": proj or "no project", "title": _flat(redact(meta.get("title"))) or "(no title)",
                             "harness": harness, "id": sid, "role": t["role"], "snippet": snippet(t.get("text"), needle),
                             "turns": n})
    floor = datetime.min.replace(tzinfo=timezone.utc)
    hits.sort(key=lambda h: (h["when"] or floor, h["id"]), reverse=True)
    for h in hits:
        h.pop("when")
    return {"hits": hits[:limit], "sessions": len(hits), "turns": turns, "searched": searched, "errors": errors}
