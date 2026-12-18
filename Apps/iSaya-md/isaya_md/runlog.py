r"""The crash log of `run.py serve`: enough to tell when the server stopped and where it failed, and nothing private.

<data folder>\server.log has one line per event: ISO time, pid, port, event. `started`, `stopped <reason>` on a normal exit, and
`error <where> <type>` for an uncaught error, with its frames below it as file name, line and function. Never the error's message
and never request data, because both can name private files. faulthandler writes hard crashes to the same file.

<data folder>\server.alive holds the time of the last sign of life. A process killed from outside writes nothing, so `started` with
no `stopped`, plus this time, tells when it died.

Nothing here may stop or slow the server: every write is inside try/except, and nothing writes to stderr, which pythonw does not have.
"""
import faulthandler
import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

MAX_BYTES = 256 * 1024
ALIVE_SECONDS = 60
MAX_FRAMES = 40  # the last ones are where it failed; a RecursionError has a thousand


def now():
    """The current local time as an ISO string, to the second."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def frames(tb):
    """The frames of a traceback as lines of file name, line and function. Never the source line or any value."""
    found = list(traceback.walk_tb(tb))[-MAX_FRAMES:]
    return [f"  {Path(frame.f_code.co_filename).name}:{line} in {frame.f_code.co_name}" for frame, line in found]


class RunLog:
    """The server's log file and its alive marker, so the launcher can tell a running server from a dead one."""
    def __init__(self, folder, port, alive_seconds=ALIVE_SECONDS):
        self.folder = Path(folder)
        self.log = self.folder / "server.log"
        self.alive = self.folder / "server.alive"
        self.port = port
        self.alive_seconds = alive_seconds
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._fault = None  # the open file faulthandler writes to
        self._hooks = None  # what stop() still has to put back
        self._before = None  # the hooks to pass an error on to; a thread may still hold ours after stop()

    def start(self):
        """Writes `started`, then listens for errors. Undone by stop()."""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        self._write("started")
        self._beat()
        with self._lock:
            self._fault_on()
        self._hooks = self._before = sys.excepthook, threading.excepthook
        sys.excepthook, threading.excepthook = self._on_uncaught, self._on_thread
        try:
            threading.Thread(target=self._beating, name="runlog-alive", daemon=True).start()
        except Exception:
            pass

    def error(self, where, kind, tb):
        """One uncaught error: its type and frames only."""
        try:
            text = "\n".join([f"error {where} {kind.__qualname__}", *frames(tb)])
        except Exception:
            text = f"error {where}"
        self._write(text)

    def stop(self, reason=None):
        """Undoes start(). `reason` writes the `stopped` line: None means this was no normal exit."""
        self._done.set()
        if self._hooks:
            sys.excepthook, threading.excepthook = self._hooks
            self._hooks = None
        if reason:
            self._write(f"stopped {reason}")
        with self._lock:
            self._fault_off()

    def _on_uncaught(self, kind, value, tb):
        self.error("main", kind, tb)
        self._before[0](kind, value, tb)

    def _on_thread(self, args):
        if args.exc_type is not SystemExit:  # how a thread ends itself on purpose
            self.error("thread", args.exc_type, args.exc_traceback)
        self._before[1](args)

    def _write(self, text):
        try:
            data = f"{now()} pid={os.getpid()} port={self.port} {text}\n".encode("utf-8", "replace")
            with self._lock:
                self._rotate()
                with open(self.log, "ab") as file:
                    file.write(data)
        except Exception:
            pass

    def _rotate(self):
        """server.log becomes server.log.1 at MAX_BYTES. Windows cannot rename a file that is open, so faulthandler lets go first."""
        try:
            if self.log.stat().st_size < MAX_BYTES:
                return
        except OSError:
            return
        held = self._fault is not None
        self._fault_off()
        try:
            os.replace(self.log, self.log.with_name(self.log.name + ".1"))
        except OSError:
            pass  # another program has it open: the next write tries again
        if held:
            self._fault_on()

    def _fault_on(self):
        try:
            self._fault = open(self.log, "ab")
            faulthandler.enable(file=self._fault)  # always a file: under pythonw there is no stderr
        except Exception:
            self._fault_off()

    def _fault_off(self):
        try:
            if self._fault is not None:
                faulthandler.disable()
                self._fault.close()
        except Exception:
            pass
        self._fault = None

    def _beat(self):
        try:
            spare = self.alive.with_name(self.alive.name + ".tmp")  # so a kill in mid-write cannot leave it empty
            spare.write_text(now() + "\n", encoding="utf-8")
            os.replace(spare, self.alive)
        except Exception:
            pass

    def _beating(self):
        while not self._done.wait(self.alive_seconds):
            self._beat()
