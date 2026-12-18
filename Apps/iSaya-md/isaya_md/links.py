"""Turns raw links into links between listed files, and works out the backlinks.

Rule for [[name]], case-insensitive, with or without .md: the same folder, then the same project, then a unique name
anywhere, else ambiguous with the candidates kept. README, STATUS and AGENTS exist in every project, so the order matters.
[[folder/name]] uses the same rule on the files whose path ends that way. Workbench and Library count as one project each.

Relative [text](x.md) links point at exactly one path, and must be a listed file. Backlinks come from resolved links only.

Mentions are paths in inline code, such as `notes/plan.md`. They never change `links` or `backlinks`. A mention counts when
it names exactly one listed file, tried in this order: relative to the file's own folder, an absolute path, then the
[[folder/name]] rule above. Ambiguous or missing ones are dropped, and a file never mentions itself. Row fields: `mentions`
([{target, line, to}], resolved only) and `mentioned_by` (sorted file ids).
"""
import os
import re
from collections import defaultdict

from isaya_core.ids import path_key as key

MD_SUFFIX = re.compile(r"\.md$", re.I)


def _name_key(name):
    return MD_SUFFIX.sub("", name.replace("\\", "/").strip("/").removeprefix("./")).lower()


def _slashed(file):
    return MD_SUFFIX.sub("", file["_key"].replace("\\", "/")).lower()


def _scope(file):
    return file["source"], file["project"]


def _pick_wiki(file, name, by_name):
    """(status, target file or None, candidates) for this [[name]] written in this file."""
    wanted = _name_key(name)
    found = by_name.get(wanted.rsplit("/", 1)[-1], [])
    if "/" in wanted:
        found = [f for f in found if _slashed(f).endswith("/" + wanted)]
    folder = os.path.dirname(file["_key"])
    for tier in ([f for f in found if os.path.dirname(f["_key"]) == folder],
                 [f for f in found if _scope(f) == _scope(file)], found):
        if len(tier) == 1:
            return "ok", tier[0], []
        if tier:
            return "ambiguous", None, [f["id"] for f in tier]
    return "missing", None, []


def _pick_md(file, target, by_key):
    found = by_key.get(key(os.path.normpath(os.path.join(os.path.dirname(file["path"]), target))))
    return ("ok", found, []) if found else ("missing", None, [])


def _pick_mention(file, target, by_key, by_name):
    """The one listed file this inline-code path names, or None."""
    here = by_key.get(key(os.path.normpath(os.path.join(os.path.dirname(file["path"]), target))))
    if here is None and os.path.isabs(target):
        here = by_key.get(key(os.path.normpath(target)))
    if here is None:
        status, here, _ = _pick_wiki(file, target, by_name)
        if status != "ok":
            return None
    return None if here is file else here


def resolve_all(files):
    """Fills each file's `links` (adds status, to, candidates), `backlinks` (sorted file ids), `mentions` (adds to; resolved
    ones only) and `mentioned_by` (sorted file ids). Files need `_key` and `id`. The raw link dicts may be shared with the parse cache, so they are copied, never changed."""
    by_key = {f["_key"]: f for f in files}
    by_name = defaultdict(list)
    for f in files:
        by_name[_name_key(f["name"])].append(f)
    backlinks, mentioned = defaultdict(set), defaultdict(set)
    for f in files:
        links = []
        for raw in f["links"]:
            if raw["kind"] == "wiki":
                status, target, candidates = _pick_wiki(f, raw["target"], by_name)
            else:
                status, target, candidates = _pick_md(f, raw["target"], by_key)
            links.append({**raw, "status": status, "to": target["id"] if target else None, "candidates": candidates})
            if target and target is not f:
                backlinks[target["id"]].add(f["id"])
        f["links"] = links
        mentions = []
        for raw in f.get("mentions", []):
            target = _pick_mention(f, raw["target"], by_key, by_name)
            if target:
                mentions.append({**raw, "to": target["id"]})
                mentioned[target["id"]].add(f["id"])
        f["mentions"] = mentions
    for f in files:
        f["backlinks"] = sorted(backlinks[f["id"]])
        f["mentioned_by"] = sorted(mentioned[f["id"]])
