"""Names for walked folders: where a root lives, and which root holds a file."""
import os

from .places import _key, is_inside


def where(root, workspaces_root):
    """"workspace" (inside the workspaces folder), "repo" (it or a folder above it has .git, a folder or a worktree's file:
    an app folder inside a monorepo is a repo too) or "folder"."""
    if workspaces_root and is_inside(root, workspaces_root):
        return "workspace"
    return "repo" if _git_top(root) else "folder"


def _git_top(root):
    """The nearest folder at or above root that holds .git, or None."""
    here = os.path.abspath(root)
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return here
        up = os.path.dirname(here)
        if up == here:
            return None
        here = up


def root_of(path, roots):
    """The deepest root that holds this file (the root itself as given), or None if none does."""
    return finder(roots)(path)


def finder(roots):
    """root_of for many files: a function path -> root that looks each root up on disk only once (a lookup costs far more than
    the comparison). Build a new one when the roots change."""
    keyed = []
    for root in roots:
        try:
            keyed.append((_key(root), root))
        except (OSError, ValueError, RuntimeError):
            pass  # a root that cannot be looked up holds nothing
    keyed.sort(key=lambda k: -len(k[0]))  # the deepest first; of two equal ones the first given

    def find(path):
        try:
            p = _key(path)
        except (OSError, ValueError, RuntimeError):
            return None
        return next((root for k, root in keyed if p == k or p.startswith((k + os.sep, k + "/"))), None)
    return find
