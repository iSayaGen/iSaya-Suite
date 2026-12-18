"""Replay adapter: plays a recorded session (a fixture JSONL file) into an iSaya event log.

It proves the dashboard runs with no real harness at all, it feeds the tests, and it is the demo mode
for people who do not use Claude Code. Fixture lines are normal events (docs/events.md) except:
  dt       seconds after the start of the recording (instead of ts)
  paths    cwd / file / preview may be relative to the fixture's folder
  session  a short name; each run gets its own id (replay-<name>-<run>), so runs never merge
v and harness ("replay") are set here.

Writes only into a separate data folder, never into your real log by accident:
  $env:ISAYA_HOME = "$env:TEMP\\isaya-demo"
  python server.py 8766                            # a second dashboard on that folder: http://127.0.0.1:8766
  python adapters/replay/replay.py                 # demo.jsonl in real time (--speed 4 = faster)
  python adapters/replay/replay.py --instant       # everything at once
or name the target log yourself with --into PATH.
"""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from isaya_terminal import events  # noqa: E402

PATH_KEYS = ("cwd", "file", "preview")


def load(fixture):
    """The fixture's lines as dicts (blank lines and // comments skipped)."""
    out = []
    for n, line in enumerate(Path(fixture).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        try:
            out.append(json.loads(line))
        except ValueError as e:
            raise ValueError(f"{fixture}:{n}: not JSON ({e})") from None
    return out


def build(raw, base, now, run):
    """Fixture lines -> (events ready to append, problems). Timestamps end at `now`."""
    last = max((r.get("dt", 0) for r in raw), default=0)
    out, problems = [], []
    for i, r in enumerate(raw, 1):
        e = dict(r)
        dt = e.pop("dt", 0)
        e.update(v=events.VERSION, harness="replay", ts=now - (last - dt),
                 session=f"replay-{e.get('session') or 'demo'}-{run}")
        for k in PATH_KEYS:
            if e.get(k) and not Path(e[k]).is_absolute():
                e[k] = str((base / e[k]).resolve())
        problems += [f"event {i}: {p}" for p in events.validate(e)]
        out.append((dt, e))
    return out, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description="Play a recorded session into an iSaya event log.")
    ap.add_argument("fixture", nargs="?", default=str(HERE / "demo.jsonl"))
    ap.add_argument("--into", help="events.jsonl to append to (default: the log in ISAYA_HOME)")
    ap.add_argument("--instant", action="store_true", help="write everything at once")
    ap.add_argument("--speed", type=float, default=1.0, help="2 = twice as fast")
    a = ap.parse_args(argv)

    if a.into:
        target = Path(a.into)
    elif os.environ.get("ISAYA_HOME"):
        target = events.LOG
    else:
        print("Refusing to write demo events into your real iSaya log.\n"
              "Set ISAYA_HOME to a separate folder first, or pass --into PATH.")
        return 2

    fixture = Path(a.fixture)
    run = uuid.uuid4().hex[:6]
    planned, problems = build(load(fixture), fixture.parent, time.time(), run)
    if problems:
        print("Fixture does not match the event format (docs/events.md):\n  " + "\n  ".join(problems))
        return 1

    prev = planned[0][0] if planned else 0
    for dt, e in planned:
        if not a.instant:
            time.sleep(max(0.0, dt - prev) / max(a.speed, 0.01))
            e["ts"] = time.time()
        prev = dt
        events.append(e, target)
    print(f"Replayed {len(planned)} events as session replay-…-{run} into {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
