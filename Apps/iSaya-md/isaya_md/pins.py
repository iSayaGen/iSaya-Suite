"""Comments: what stays iSaya-md's own. The store itself (comments.json, its lock, normalise, anchors) is isaya-core's
`isaya_core.comments` (decision 0018); this module finds where the file of a lost pin went.

A pin whose path is gone from the list is lost. That is worked out, never stored, so a file that comes back has its pins back.
When the list moved, `Seeker` looks in a thread of its own for the files of gone paths by what they hold (`find_moves`) and lets
the store follow a clear match. The server compares text only here: a block is a piece of its file, so a normalised block is a
piece of the normalised file, and no Markdown parser is needed.
"""
import os
import threading
import time

from isaya_core.comments import StoreError, holds, normalise

MIN_CHARS = 40  # a block shorter than this proves nothing about where a file went, however rare it looks
MIN_WORDS = 6
NO_PROOF = ("heading", "rule", "reference", "comment")  # `## Notes` and `---` are in many files
SEARCH_BYTES = 64_000_000  # a search reads at most this much; beyond it, nothing counts as clear


def proves(pin):
    """Whether finding this block says anything about where its file went."""
    anchor = pin["anchor"]
    return pin.get("el") not in NO_PROOF and anchor["size"] >= MIN_CHARS and len(anchor["sample"].split(" ")) >= MIN_WORDS


def find_moves(wanted, rows, read, budget=SEARCH_BYTES, status=None):
    """Where the files of gone paths went, by what they held. wanted: {key: [pin]}. rows: listed files. read(row): its text, or None.

    Returns ({key: row}, {key: [row]}): the clear matches, and for every key the files that hold any of its blocks.
    Clear means one file holds them, no other file holds any, and it has at least half of them: the rest may have been edited
    along the way, but a file with a single quoted paragraph out of many is not the same file. A file copied to two places
    is not clear. A search that could not look everywhere proves nothing, because a second copy may lie where it did not look.
    If `status` is a dict, it gets `complete`: whether every file was looked at (the caller retries an incomplete search).
    """
    proof = {}
    for k, pins in wanted.items():
        found = {p["anchor"]["hash"]: p["anchor"] for p in pins if proves(p)}
        if found:
            proof[k] = list(found.values())
    held = {k: {} for k in proof}
    complete = True
    spent = 0
    for row in sorted(rows, key=lambda r: r["size"]) if proof else ():
        spent += row["size"]
        if spent > budget:
            complete = False
            break
        text = read(row)
        if text is None:
            complete = False
            continue
        text = normalise(text)
        for k, anchors in proof.items():
            hits = sum(1 for a in anchors if holds(text, a))
            if hits:
                held[k][row["path"]] = (row, hits)
        time.sleep(0)  # a long search must not hold up the requests
    if status is not None:
        status["complete"] = complete
    clear = {}
    for k, files in held.items():
        if complete and len(files) == 1:
            row, hits = next(iter(files.values()))
            if hits * 2 >= len(proof[k]):
                clear[k] = row
    return clear, {k: [row for row, _ in files.values()] for k, files in held.items()}


class Seeker:
    """Looks for the files of gone paths, in a thread of its own, so the heartbeat never waits for it.

    notice(snapshot) runs on every tick and only compares a number. When the list moved, a thread looks whether there is
    anything to do: the list can be trusted, some pinned path is gone, and the listed paths are not the ones the last search
    already looked at, so a file that was only saved costs nothing. One search at a time; news during a search leads to one more.
    """

    def __init__(self, store, current, read, healthy):
        self.store = store
        self._current = current  # () -> the newest snapshot
        self._read = read  # row -> text or None
        self._healthy = healthy  # snapshot -> True when every source was really looked at
        self._lock = threading.Lock()
        self._rev = None
        self._looked = None
        self._thread = None
        self._again = False
        self.finished = 0  # moves when a search has ended: one that found nothing clear writes nothing the heartbeat could see
        self.unclear = {}  # key -> rows that hold some of its blocks
        self.trouble = ""

    @property
    def searching(self):
        with self._lock:
            return self._thread is not None

    def notice(self, snapshot):
        if snapshot.rev == self._rev:
            return
        self._rev = snapshot.rev
        with self._lock:
            if self._thread is not None:
                self._again = True
            else:
                self._thread = threading.Thread(target=self._run, name="pins-seeker", daemon=True)
                self._thread.start()

    def wait(self, timeout=30):
        """For tests."""
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _run(self):
        while True:
            try:
                self.search()
                self.trouble = ""
            except Exception as e:  # a search that fails must not end in silence; the pins stay lost, and safe
                self._looked = None
                self.trouble = str(e) if isinstance(e, StoreError) else f"The search for moved files stopped ({e.__class__.__name__})."
            with self._lock:
                if not self._again:
                    self._thread = None
                    self.finished += 1  # after _thread: whoever sees this number must also see that the search is over
                    return
                self._again = False

    def search(self):
        snapshot = self._current()
        if not self._healthy(snapshot):
            return
        listed = frozenset(snapshot.by_key)
        gone = self.store.gone(listed)
        look = (listed, frozenset(gone))
        if not gone:
            self.unclear = {}
        if not gone or look == self._looked:
            return
        self._looked = None
        wanted = {k: e["pins"] for k, e in gone.items() if not os.path.exists(e["path"])}  # still on disk: it left the list, it did not move
        status = {}
        clear, holding = find_moves(wanted, snapshot.files, self._read, status=status)
        if status.get("complete", True):  # a search that missed a locked file or hit the budget is tried again on the next change of the list
            self._looked = look
        for k, row in clear.items():
            self.store.follow(k, row["path"])
        self.unclear = {k: rows for k, rows in holding.items() if k not in clear}
