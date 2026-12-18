"""/watch library: keep what Claude learned from a video, drop the big video file.

/watch works in a session's temporary scratchpad (Temp\\claude\\<project>\\<session>\\scratchpad\\...\\watch-xxxx):
the downloaded video (tens of MB), a huge yt-dlp info file, plus small frames and captions.
Once a run is older than KEEP_DAYS, this copies the small, reusable part into ~/.claude/watch-library/
(frames, captions, a short info.json with title / channel / link) and then removes the temporary run folder,
so the video is gone and the collection grows by well under 1 MB per video.
"""
import json
import os
import re
import shutil
import time
from pathlib import Path

from isaya_terminal import paths

# Claude's session scratchpads: under %LOCALAPPDATA% (follows the environment, so tests can redirect it)
TEMP = (Path(os.environ["LOCALAPPDATA"]) if os.environ.get("LOCALAPPDATA") else Path.home() / "AppData" / "Local") / "Temp" / "claude"

LIBRARY = paths.CLAUDE / "watch-library"  # made by Claude's /watch skill, so it lives with the harness
KEEP_DAYS = 3
MEDIA = {".mp4", ".webm", ".mkv", ".mov", ".m4a", ".mp3", ".wav", ".opus", ".part"}
INFO_KEYS = ("title", "uploader", "channel", "webpage_url", "duration", "upload_date", "description")


def runs():
    """Every /watch run folder in any session scratchpad."""
    found = []
    # os.walk with no onerror simply skips folders it can't open (some temp paths are longer than Windows allows)
    for d, dirs, _ in os.walk(TEMP):
        keep = []
        for x in dirs:
            if x.startswith("watch-") and "scratchpad" in d:
                found.append(Path(d) / x)  # a run: don't look inside it
            elif x != "frames":
                keep.append(x)
        dirs[:] = keep
    return found


def _slug(s):
    return re.sub(r"[^\w\- ]+", "", s).strip().replace(" ", "-")[:60] or "video"


def archive(run):
    info = {}
    for f in run.rglob("*.info.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            info = {k: d[k] for k in INFO_KEYS if d.get(k)}
            if isinstance(info.get("description"), str):
                info["description"] = info["description"][:2000]
        except (OSError, ValueError):
            pass
        break
    day = time.strftime("%Y-%m-%d", time.localtime(run.stat().st_mtime))
    dest = LIBRARY / f"{day}_{_slug(info.get('title', run.name))}"
    n = 2
    while dest.exists():  # same title twice: number it
        dest = dest.with_name(f"{dest.name.rsplit('~', 1)[0]}~{n}")
        n += 1
    dest.mkdir(parents=True)
    for f in run.rglob("*"):
        if not f.is_file() or f.suffix.lower() in MEDIA or f.name.endswith(".info.json"):
            continue
        rel = Path("frames") / f.name if f.suffix.lower() in (".jpg", ".jpeg", ".png") else Path(f.name)
        (dest / rel).parent.mkdir(exist_ok=True)
        shutil.copy2(f, dest / rel)
    (dest / "info.json").write_text(json.dumps({**info, "run": run.name, "archived": time.strftime("%Y-%m-%d")},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(run, ignore_errors=True)  # the temporary run, video included
    return dest


def sweep():
    """Archive every run older than KEEP_DAYS. Returns how many were archived."""
    done, cutoff = 0, time.time() - KEEP_DAYS * 86400
    for run in runs():
        try:
            if run.stat().st_mtime < cutoff:
                archive(run)
                done += 1
        except OSError:
            continue
    return done


if __name__ == "__main__":
    print(f"Archived {sweep()} /watch run(s) into {LIBRARY}")
