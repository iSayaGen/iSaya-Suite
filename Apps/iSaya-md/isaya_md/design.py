"""The design to show: iSaya Terminal's live state, else the last good state from memory, else the default.

The state comes from isaya_core.design.read(): the running Terminal, else design.json in the Terminal's data folder. The values reach
CSS, so it is checked again with the core's validate() here. No code of the Terminal is imported.

`live` means a Terminal window is open. The Terminal's server stops with its window, so everything else is one state: closed.
"""
import copy
import math
import threading

DEFAULT = {
    "v": 1,
    "design": {"id": "sphere", "name": "Vault Sphere", "group": "orb"},
    "scheme": None,
    "tokens": {"bg": "#0a0a0b", "panel": "#101012", "panel2": "#151518", "line": "#232327", "line2": "#2e2e33",
               "accent": "#ff5a2c", "accent2": "#ff8a4c"},
    "background": "#0a0a0b",
    "morph": None,
    "live": False,
    "default": True,
}


def _progress(value):
    """A morph's progress from 0 to 1. validate() drops this field, so it is checked here; bad input counts as 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0
    return min(1, max(0, value))


LIVE_URL = None  # tests point this at a closed port, so a running Terminal never answers; None: the core's address


class Design:
    """The design to show: the live Terminal's, else the last good one, else DEFAULT."""
    def __init__(self, terminal):
        self.terminal = terminal
        self._last = None
        self._lock = threading.Lock()

    def _clean(self):
        """The Terminal's state now, as a clean record; None if there is none or it does not pass."""
        try:
            core = self.terminal.core
            data = self.terminal.folders().data
            state = core.design.read(LIVE_URL or core.design.URL)  # no path: None means the server did not answer
            server = state is not None
            if not server:
                saved = None if data is None else core.design.load(data / "design.json")
                if saved is None:
                    return None
                state = core.design.current(saved)
            record = core.design.validate(state)
            record["live"] = server and state.get("live") is True
            if record["morph"]:
                record["morph"]["progress"] = _progress(state["morph"].get("progress"))
            return record
        except Exception:  # not only ValueError: a body that is not an object raises other errors
            return None

    def now(self):
        record = self._clean()
        with self._lock:
            if record:
                self._last = record
                return copy.deepcopy(record)
            if self._last:
                return {**copy.deepcopy(self._last), "live": False}
        return copy.deepcopy(DEFAULT)
