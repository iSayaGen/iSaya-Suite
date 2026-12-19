"""Claude Code adapter, provider part: everything the dashboard ASKS Claude Code for (the hook part, hook.py,
pushes events). The core server only talks to this through the methods below (see providers.py for the contract):

  catalog()            skills, mods, hook count, output style (~/.claude scan)
  folders()            one raw row per ~/.claude/projects folder: its sessions (id, first cwd), memories, project skills
  folder_key(path)     Claude's folder name for a working folder (the core matches folders to its projects with it)
  titles()             session id -> session name (from the transcripts)
  groups()             session id -> sidebar group name (Claude desktop app, read-only; sidebar.py)
  usage_cache()        per session: context size + prompt-cache warmth (usage.py)
  usage_board(days, vault, build_skills)   all tokens per session / skill, days 0 = all time (usage.py)
  mods(), knows(), cheat_*()   the cheat sheet of the mods' commands (cheatskill.py)
  mod_state(id)        is this mod installed, and is it on?   apply_mods(changes)  write them to settings.json
  disk_rows()          what Claude keeps on the drive (Disk window)
  background()         loops to run in the server (the /watch library sweep)
  sweep_vault(v, id)   copy the sessions into the vault (vault_copy.py); returns the report
  past_sessions(folder), past_events(file)   sessions from before the install, as events (past.py)
  parse_transcript(p)  one raw transcript -> turns: prompts and replies only (transcript.py), for vault search
"""
import json
import re
import sys
import time
from contextlib import nullcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))  # the app folder: core helpers (vaultlib)
import cheatskill  # noqa: E402  the cheat sheet: the /isaya-cheatsheet skill and what comes back from it
import install  # noqa: E402  the one writer of settings.json (backups, change-time check, atomic replace)
import sidebar  # noqa: E402  the Claude desktop app's sidebar groups
from isaya_core.adapters.claude_code import session  # noqa: E402  opens a session with the prompt typed in
from isaya_terminal import vaultlib  # noqa: E402  core: load_json
import usage  # noqa: E402  token usage + prompt-cache warmth, read from Claude's transcripts
import watchlib  # noqa: E402  /watch runs -> small reusable library, videos dropped


load_json = vaultlib.load_json  # missing or unreadable -> default (shared with the core server)


def frontmatter(md):
    """name/description from a SKILL.md or memory file header."""
    out = {}
    try:
        lines = Path(md).read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return out
    if lines[:1] == ["---"]:
        for line in lines[1:40]:
            if line.strip() == "---":
                break
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip().strip('"')
    return out


def scan_skills(root, source):
    out = []
    for md in Path(root).glob("*/SKILL.md"):
        fm = frontmatter(md)
        out.append({"name": fm.get("name") or md.parent.name, "desc": fm.get("description", "")[:220], "source": source, "path": str(md)})
    return out


def first_cwd(path):
    """The first cwd in a transcript's first 50 lines (the copier's rule, vault_copy.transcript_info), or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for _, line in zip(range(50), f):
                if '"cwd"' in line:
                    try:
                        cwd = json.loads(line).get("cwd")
                    except ValueError:
                        continue
                    if isinstance(cwd, str) and cwd.strip():
                        return cwd
    except OSError:
        pass
    return None


class ClaudeCodeProvider:
    name = "claude-code"
    capabilities = frozenset({"projects", "skills", "mods", "memories", "titles", "usage", "groups", "vault", "cheatsheet", "past"})
    build_skills = ("isaya-appbuilder",)  # skills whose work goes on after the next message (Token usage); local.json adds more

    def __init__(self, claude, project_name, remap=None, app_dir=None):
        self.claude = Path(claude)
        self.app_dir = app_dir  # the Claude desktop app's folder (%APPDATA%\Claude)
        self._groups = (0.0, {})  # (when read, result): the page asks every 15 s
        self.settings = self.claude / "settings.json"
        self.project_name = project_name  # folder -> project name (the core's aliases)
        self._titles = {}  # transcript path -> (bytes already read, last title found)
        self._cwds = {}  # transcript path -> its first cwd (it never changes), or its size while none was found yet
        usage.REMAP.update(remap or {})

    # ---------- catalog: what is installed ----------
    def _installed(self):
        got = load_json(self.claude / "plugins" / "installed_plugins.json", {})
        got = got.get("plugins") if isinstance(got, dict) else None
        return got if isinstance(got, dict) else {}

    def catalog(self):
        settings = load_json(self.settings, {})
        enabled = settings.get("enabledPlugins", {})
        mods = []
        skills = [s for s in scan_skills(self.claude / "skills", "you") if s["name"] != cheatskill.SKILL]  # iSaya's own helper, not for the person
        for pid, entries in self._installed().items():
            e = entries[0] if entries else {}
            path = Path(e.get("installPath", ""))
            mod_skills = scan_skills(path / "skills", pid.split("@")[0]) if path.exists() else []
            if enabled.get(pid):  # the skills of a switched-off mod do not work
                skills += mod_skills
            commands = [c.stem for c in (path / "commands").glob("*.md")] if path.exists() else []
            manifest = load_json(path / ".claude-plugin" / "plugin.json", {})
            mods.append({
                "id": pid, "name": pid.split("@")[0], "version": e.get("version", ""),
                "enabled": bool(enabled.get(pid)), "desc": manifest.get("description", "")[:200],
                "skills": [s["name"] for s in mod_skills], "commands": commands,
                "cmds": [{"cmd": "/" + s["name"], "desc": s["desc"]} for s in mod_skills],  # the core adds the cheat sheet's
                "installed": e.get("installedAt", ""),
            })

        hooks = sum(len(g.get("hooks", [])) for groups in settings.get("hooks", {}).values() for g in groups)
        return {"mods": mods, "skills": skills, "hooks": hooks, "model_style": settings.get("outputStyle", "")}

    # ---------- the cheat sheet: what the core's keeper asks (isaya_terminal/cheatsheet.py) ----------
    def mods(self):
        """[{id, version, path, enabled}] of every installed mod whose folder is there."""
        enabled = load_json(self.settings, {}).get("enabledPlugins", {})
        return [{"id": pid, "version": str(e[0].get("version") or "0"), "path": e[0]["installPath"], "enabled": bool(enabled.get(pid))}
                for pid, e in self._installed().items() if e and e[0].get("installPath") and Path(e[0]["installPath"]).is_dir()]

    def installed(self):
        """The ids of all installed mods, or None when the list cannot be read: then nobody may conclude that a mod is gone."""
        try:
            got = json.loads((self.claude / "plugins" / "installed_plugins.json").read_text(encoding="utf-8-sig"))["plugins"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return set(got) if isinstance(got, dict) else None

    def uninstall(self, pid):
        """The command that uninstalls a mod."""
        entry = (self._installed().get(pid) or [{}])[0]
        scope = entry.get("scope")
        return f"claude plugin uninstall {pid}" + (f" --scope {scope}" if scope in ("project", "local") else "")

    def _mod_path(self, pid):
        return next((m["path"] for m in self.mods() if m["id"] == pid), None)

    def knows(self, pid, word):
        path = self._mod_path(pid)
        return bool(path) and cheatskill.knows(path, pid, word)

    def cheat_prepare(self, ids):
        return cheatskill.prepare(self.claude / "skills", [m for m in self.mods() if m["id"] in ids])

    def cheat_note(self, ids):
        return cheatskill.note(ids)

    def cheat_drafts(self, since):
        return cheatskill.drafts(self.claude, since)

    def cheat_start(self, ids, folder):
        """A new session in the desktop app with the command typed in; without the app: the command to paste."""
        prompt = f"/{cheatskill.SKILL} {' '.join(ids)}"
        got = session.start_session(str(folder), prompt)
        return {"mode": "opened" if got["mode"] == "desktop_prefilled" else "copy", "prompt": prompt, "reason": got["reason"] or ""}

    # ---------- folders: the raw material of the Projects panel (the core rolls them up into projects) ----------
    def _first_cwd(self, f, size):
        got = self._cwds.get(str(f))
        if isinstance(got, str):
            return got
        if got == size:  # no cwd yet and the file did not grow: do not read it again
            return None
        cwd = first_cwd(f)
        self._cwds[str(f)] = cwd if cwd else size
        return cwd

    def folders(self):
        """[{key, sessions: [{id, cwd, last}], memories: [{name, desc}], skills: [...], last}], one per ~/.claude/projects
        folder. Nothing is named here: which project a folder belongs to is the core's decision (grouping.project_list).
        Transcripts are only read (their first lines, once each)."""
        out = []
        for folder in sorted((self.claude / "projects").glob("*")):
            if not folder.is_dir():
                continue
            sessions = []
            for jl in sorted(folder.glob("*.jsonl")):
                try:
                    st = jl.stat()
                except OSError:
                    continue
                sessions.append({"id": jl.stem, "cwd": self._first_cwd(jl, st.st_size), "last": st.st_mtime})
            mems = []
            for m in sorted((folder / "memory").glob("*.md")):
                if m.name != "MEMORY.md":
                    fm = frontmatter(m)
                    mems.append({"name": fm.get("name") or m.stem, "desc": fm.get("description", "")})
            cwd = next((s["cwd"] for s in sessions if s["cwd"]), None)
            try:
                last = folder.stat().st_mtime
            except OSError:
                last = 0
            out.append({"key": folder.name, "sessions": sessions, "memories": mems, "last": last,
                        "skills": scan_skills(Path(cwd) / ".claude" / "skills", "") if cwd else []})
        return out

    def folder_key(self, path):
        """Claude's folder name for a working folder: every character but A-Z, a-z and 0-9 becomes "-". None for a
        name over 200 characters (Claude shortens those with a hash, so they cannot be matched by name)."""
        key = re.sub(r"[^A-Za-z0-9]", "-", str(path))
        return key if len(key) <= 200 else None

    # ---------- session names + token usage (from the transcripts) ----------
    def titles(self):
        """Session id -> its name, from the last "custom-title" line of each transcript touched in the last 14 days.
        Only the new bytes of a growing transcript are read again."""
        out, cutoff = {}, time.time() - 14 * 86400
        for f in (self.claude / "projects").glob("*/*.jsonl"):
            try:
                st = f.stat()
                if st.st_mtime < cutoff:
                    continue
                done, title = self._titles.get(str(f), (0, ""))
                if st.st_size < done:
                    done, title = 0, ""  # file was rewritten: read it from the start
                if st.st_size > done:
                    with open(f, "rb") as fh:
                        fh.seek(done)
                        chunk = fh.read(st.st_size - done)
                        chunk = chunk[:chunk.rfind(b"\n") + 1]  # a half-written last line is read next time
                        for line in chunk.splitlines():
                            if b'"custom-title"' in line:
                                try:
                                    title = json.loads(line).get("customTitle") or title
                                except ValueError:
                                    pass
                    self._titles[str(f)] = (done + len(chunk), title)
                if title:
                    out[f.stem] = title
            except OSError:
                continue
        return out

    def groups(self):
        """Session id -> sidebar group name, re-read at most every 10 s (about 45 small files)."""
        at, got = self._groups
        if time.monotonic() - at > 10:
            got = sidebar.read_groups(self.app_dir)
            self._groups = (time.monotonic(), got)
        return got

    def usage_cache(self):
        return usage.cache()

    def usage_board(self, days, vault=None, build_skills=()):
        return usage.board(days, vault, build_skills)

    # ---------- mods: switch plugins on / off in settings.json ----------
    def mod_state(self, pid):
        """None = not an installed mod; else whether it is on right now."""
        if pid not in self._installed():
            return None
        return bool(load_json(self.settings, {}).get("enabledPlugins", {}).get(pid))

    def apply_mods(self, changes):
        """Write {mod id: on/off} into settings.json. Returns (done, message); not done = try again later."""
        try:
            stat = self.settings.stat()
            text = self.settings.read_text(encoding="utf-8-sig")
            data = json.loads(text)
        except Exception as e:
            return False, f"settings.json could not be read ({e.__class__.__name__}); nothing changed"
        data.setdefault("enabledPlugins", {}).update(changes)
        try:
            install.write(self.settings, data, text, stat.st_mtime)  # the installer's writer: same backups and checks
        except install.Changed:  # Claude wrote meanwhile: try again next round
            return False, ""
        except PermissionError:
            return False, "settings.json was locked; will retry"
        return True, ("Applied: " + ", ".join(f"{k.split('@')[0]} {'on' if v else 'off'}" for k, v in changes.items())
                      + ". New sessions use it; running ones after /reload-plugins.")

    # ---------- the vault: copy transcripts byte for byte (vault_copy.py) ----------
    def sweep_vault(self, vault, only_session=None):
        import vault_copy  # lazy: only vault runs pay for it
        return vault_copy.sweep(self.claude, self.app_dir, vault, only_session)

    def parse_transcript(self, path):
        import transcript  # lazy: only searches pay for it
        return transcript.parse(path)

    # ---------- sessions from before the install (isaya_terminal/pastsessions.py) ----------
    def past_sessions(self, folder=None):
        import past  # lazy: only asked at server start
        return past.sessions(self.claude, folder, None if folder else sidebar.listed(self.app_dir))  # another folder: another computer's app

    def past_events(self, file):
        import past
        return past.events_of(file)

    # ---------- disk + background work ----------
    def disk_rows(self):
        vids = [f for r in watchlib.runs() for f in r.rglob("*") if f.is_file() and f.suffix.lower() in watchlib.MEDIA]
        return [
            {"name": "/watch library", "paths": [watchlib.LIBRARY], "note": "Frames, captions and info of videos Claude watched (videos removed after 3 days)."},
            {"name": "Session scratchpads", "paths": [watchlib.TEMP], "note": "Temporary work folders of all sessions (incl. /watch runs not yet archived)."},
            {"name": "Session transcripts", "paths": [self.claude / "projects"], "note": "Claude's conversation history, kept by Claude Code."},
            {"name": "/watch videos waiting", "paths": vids, "open": watchlib.TEMP,
             "note": "Downloaded videos of runs younger than 3 days; removed automatically after that."},
        ]

    def background(self, work=nullcontext):
        def watch_loop():
            """/watch runs older than 3 days: keep frames + captions in watch-library, drop the video (watchlib.py)."""
            time.sleep(60)
            while True:
                try:
                    with work():  # a run is copied, then removed: never stop in between
                        watchlib.sweep()
                except Exception as e:
                    print("watch sweep skipped:", e)
                time.sleep(6 * 3600)
        return [watch_loop]
