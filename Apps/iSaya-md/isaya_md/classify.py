"""Which group a file belongs to, derived from its place on disk and never from a folder's name alone.
(Where a root lives, workspace, repo or folder, is isaya_core.labels.where.)"""
import os

CORE = {"readme", "agents", "claude", "status", "architecture"}


def group(rel):
    """Core, Versions, Decisions, Design, Drafts or Other for a path inside its root, written with forward slashes."""
    parts = rel.lower().split("/")
    folders, stem = parts[:-1], os.path.splitext(parts[-1])[0]
    if not folders and stem in CORE:
        return "Core"
    if "versions" in folders:  # old copies: whatever is inside, it stays out of the other groups
        return "Versions"
    if any(folders[i:i + 2] == ["docs", "decisions"] for i in range(len(folders))):
        return "Decisions"
    if stem == "design" or "design" in folders:
        return "Design"
    return "Drafts" if "drafts" in folders else "Other"


PART_DEPTH = 3  # folder levels inside a repo looked at for its parts (apps/one/README.md is level 2)
NOT_A_PART = {"docs", "tests", "fixtures", "corpus", "templates", "examples"}  # a README in or below one of these describes no part
SHELVES = {"apps", "libs", "packages", "plugins", "services", "tools"}  # these only hold parts, also with a README of their own


def repo_parts(rels):
    """The parts of a repo that holds several things (apps, libraries, plugins): its folders with a README of their own, as
    paths inside the repo. The upper one wins when two lie in each other. Fewer than two: no parts, the repo is one thing."""
    found = set()
    for rel in rels:
        *folders, name = rel.split("/")
        low = [f.lower() for f in folders]
        if name.lower() == "readme.md" and 0 < len(folders) <= PART_DEPTH and low[-1] not in SHELVES and not NOT_A_PART & set(low):
            found.add("/".join(folders))
    found = {p for p in found if not any(p.startswith(q + "/") for q in found)}
    return found if len(found) > 1 else set()


def repo_name(root):
    """The folder name of the git repo that holds this root (the nearest .git at or above it), or None. For a monorepo
    this names the shared repo, not the app folder."""
    here = os.path.abspath(root)
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return os.path.basename(here) or here
        up = os.path.dirname(here)
        if up == here:
            return None
        here = up
