"""Which listed files git ignores, so the Code section can show what a public repo really holds.

One `git check-ignore --stdin -z` per repo, with every listed file of that repo at once. The answer is kept per repo until
the repo's set of files changes (a changed .gitignore alone is seen with the next new or removed file). No git, a timeout
or any error means "not ignored": nothing is ever hidden because of this, only marked.
"""
import os
import subprocess

from isaya_core.ids import path_key as key

TIMEOUT = 10  # seconds for one repo
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # pythonw would flash a console window for every git call


def repo_top(root):
    """The nearest folder at or above root that holds .git, or None."""
    here = os.path.abspath(root)
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return here
        up = os.path.dirname(here)
        if up == here:
            return None
        here = up


def check(top, paths, run=subprocess.run):
    """The keys of the paths git ignores in the repo at `top`; an empty set when git cannot tell."""
    if not paths:
        return frozenset()
    try:
        done = run(["git", "-C", top, "check-ignore", "--stdin", "-z"], input="\0".join(paths).encode("utf-8"),
                   capture_output=True, timeout=TIMEOUT, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError, ValueError):
        return frozenset()
    if done.returncode not in (0, 1):  # 1: none of them is ignored; 128: not a repo, bad path
        return frozenset()
    return frozenset(key(p) for p in done.stdout.decode("utf-8", "replace").split("\0") if p)


class Ignored:
    """Remembers git's answer per repo until that repo's files change."""
    def __init__(self, run=subprocess.run):
        self._run = run
        self._seen = {}  # repo top -> (frozenset of path keys asked, frozenset of ignored keys)

    def keys(self, paths_by_top):
        """{top: [path, ...]} -> the keys of every ignored path. Repos that are no longer listed are forgotten."""
        out, seen = set(), {}
        for top, paths in paths_by_top.items():
            asked = frozenset(key(p) for p in paths)
            hit = self._seen.get(top)
            if hit is None or hit[0] != asked:
                hit = (asked, check(top, sorted(paths), self._run))
            seen[top] = hit
            out |= hit[1]
        self._seen = seen
        return out
