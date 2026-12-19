"""Claude Code adapter, setup part: add or remove iSaya's hooks in Claude's settings.json.

Claude Code runs hook.py on every event (it writes the iSaya event log and copies finished turns into the vault). It is
registered in settings.json under "hooks". Older versions also registered launch.py at session start (it opened the dashboard);
the dashboard is opened from its shortcut now, so install takes that entry away (ecosystem decision 0016). Here:
  wanted()   the hook entries this copy of iSaya needs (this Python, this folder)
  remove()   settings without iSaya's entries (everyone else's hooks and all other settings stay)
  install()  remove() + wanted(): also fixes entries that still point at an old iSaya folder
  write()    atomic replace with backups; refuses if the file changed meanwhile or the result is not valid JSON.
             The only writer of settings.json: the provider's mod switches (provider.apply_mods) use it too.

An entry is iSaya's when it runs a hook.py / launch.py from this app folder, or from another copy of this app (a folder
that holds the Terminal's own isaya.py, hook.py and launch.py: a moved or second checkout), or from a copy that is gone: a
folder that does not exist any more and whose hook.py is registered exactly as this installer does it, on every one of its
events (gone_copies). A folder name alone never counts, so the hooks of other iSaya apps and plugins are never taken for
the Terminal's.

Backups: settings.json.isaya-install-bak is written once, the first time iSaya changes the file (the settings from before
iSaya), and never again; settings.json.isaya-install-bak-last holds the settings from just before the latest change
(an install or a mod switch).

Skills: skills/<name>/SKILL.md in this folder are templates ({{ISAYA_APP}} = the app folder). They are copied to
~/.claude/skills/<name>/. An installed copy carries the "installed by iSaya Terminal" marker, so install only
updates and uninstall only removes skills that iSaya put there; a user's own skill with the same name is left alone.
"""
import copy
import json
import os
import sys
import time
from pathlib import Path

EVENTS = ["PostToolUse", "PostToolUseFailure", "UserPromptSubmit", "Stop", "SessionStart",
          "SubagentStart", "SubagentStop", "Notification"]
SCRIPTS = {"hook.py", "launch.py"}
OWN_FILES = ("isaya.py", "hook.py", "launch.py")  # a folder holding all three is a copy of this app
BACKUP_SUFFIX = ".isaya-install-bak"  # the first backup: written once, kept for good
LAST_SUFFIX = ".isaya-install-bak-last"  # the latest backup: replaced on every write
SKILLS_SRC = Path(__file__).resolve().parent / "skills"
AGENTS_SRC = Path(__file__).resolve().parent / "agents"  # <name>.md -> ~/.claude/agents/<name>.md, by the same rules
SKILL_MARK = "<!-- installed by iSaya Terminal"
MATERIAL = "\n<!-- mods: written by iSaya Terminal, taken away again when their entries are done -->\n"  # in /isaya-cheatsheet (cheatskill.py)


def core_folder():
    """The folder of the isaya-core this app loaded (its repo, the parent of the isaya_core package), or "" without one."""
    core = sys.modules.get("isaya_core")
    return str(Path(core.__file__).resolve().parent.parent) if core is not None and getattr(core, "__file__", None) else ""


def skill_texts(app, core=None):
    """{skill name: SKILL.md text for this app folder}. {{ISAYA_CORE}}: isaya-core's folder (the /note skill runs its notes)."""
    core = core_folder() if core is None else str(core)
    if not core:  # never write PYTHONPATH = "": /note would fail on every call
        raise RuntimeError("isaya-core is not loaded, so the /note skill cannot name it. Nothing was installed.")
    return {d.name: (d / "SKILL.md").read_text(encoding="utf-8").replace("{{ISAYA_APP}}", str(app)).replace("{{ISAYA_CORE}}", core)
            for d in sorted(SKILLS_SRC.iterdir()) if (d / "SKILL.md").is_file()}


def agent_texts(app):
    """{agent name: its file's text for this app folder}: the helper of /isaya-cheatsheet, which has no tool to run, open or fetch anything."""
    return {f.stem: f.read_text(encoding="utf-8").replace("{{ISAYA_APP}}", str(app)) for f in sorted(AGENTS_SRC.glob("*.md"))}


def _plan(files, removing):
    """[(action, name)] for {name: (file, text)}: add / update / same / skip (the person's own file of that name) / remove."""
    out = []
    for name, (f, text) in files.items():
        cur = f.read_text(encoding="utf-8") if f.is_file() else None
        ours = cur is not None and SKILL_MARK in cur
        if removing:
            if ours:
                out.append(("remove", name))
        elif cur is None:
            out.append(("add", name))
        elif not ours:
            out.append(("skip", name))
        else:
            out.append(("same" if cur.split(MATERIAL)[0] == text else "update", name))
    return out


def _apply(files, plan):
    for action, name in plan:
        f, text = files[name]
        if action in ("add", "update"):
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.name + ".isaya-tmp")  # a whole file or the old one, never half of it
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, f)
        elif action == "remove":
            f.unlink()


def _skill_files(skills_dir, app):
    return {name: (Path(skills_dir) / name / "SKILL.md", text) for name, text in skill_texts(app).items()}


def _agent_files(agents_dir, app):
    return {name: (Path(agents_dir) / f"{name}.md", text) for name, text in agent_texts(app).items()}


def plan_skills(skills_dir, app, removing=False):
    """[(action, name)]: add / update / same / skip (a user's own skill of that name) / remove."""
    return _plan(_skill_files(skills_dir, app), removing)


def apply_skills(skills_dir, plan, app):
    _apply(_skill_files(skills_dir, app), plan)
    for action, name in plan:
        d = Path(skills_dir) / name
        if action == "remove" and not any(d.iterdir()):
            d.rmdir()


def plan_agents(agents_dir, app, removing=False):
    """The same for ~/.claude/agents/<name>.md."""
    return _plan(_agent_files(agents_dir, app), removing)


def apply_agents(agents_dir, plan, app):
    _apply(_agent_files(agents_dir, app), plan)


def _entry(python, script, timeout):
    return {"type": "command", "command": Path(python).as_posix(), "args": [Path(script).as_posix()],
            "async": True, "timeout": timeout}


def wanted(app, python):
    """{event: [group, ...]} that iSaya needs: hook.py on every event."""
    return {ev: [{"hooks": [_entry(python, Path(app) / "hook.py", 10)]}] for ev in EVENTS}


def _entries(settings):
    """(event, hook entry) of everything registered, whoever it belongs to. Odd shapes are skipped."""
    hooks = settings.get("hooks")
    for ev, groups in (hooks if isinstance(hooks, dict) else {}).items():
        for g in groups if isinstance(groups, list) else []:
            for h in (g.get("hooks") if isinstance(g.get("hooks"), list) else []) if isinstance(g, dict) else []:
                yield ev, h


def _fold(folder):
    return os.path.normcase(os.path.abspath(folder))


def gone_copies(settings):
    """Folders of this app that do not exist any more (it was moved, the hooks stayed), as _fold() writes them. Nothing on disk
    says what such a folder was, so the entries must: its hook.py is registered on every event of EVENTS, each time exactly as
    _entry() writes it. Another program's hooks do not look like that."""
    seen = {}
    for ev, h in _entries(settings):
        if not isinstance(h, dict) or not isinstance(h.get("args"), list) or len(h["args"]) != 1:
            continue
        script = h["args"][0]
        if not isinstance(script, str) or not script.endswith("/hook.py") or h != _entry(str(h.get("command", "")), script, 10):
            continue
        if not Path(h["command"]).name.lower().startswith("python"):
            continue
        seen.setdefault(_fold(Path(script).parent), set()).add(ev)
    return frozenset(f for f, events in seen.items() if events >= set(EVENTS) and not os.path.exists(f))


def is_ours(hook, app, gone=frozenset()):
    """True for a hook entry that runs this app's hook.py or launch.py (this folder, another copy of this app, or one of the
    `gone` folders: gone_copies())."""
    if not isinstance(hook, dict):
        return False
    command = str(hook.get("command", ""))
    args = [a for a in (hook.get("args") if isinstance(hook.get("args"), list) else []) if isinstance(a, str)]
    # whole strings first (a path with spaces), then the words of a one-line command ("python C:/x/hook.py")
    for part in [command, *args, *command.replace('"', " ").split()]:
        p = Path(part.strip())
        if p.name.lower() not in SCRIPTS:
            continue
        folder = p.parent
        if _fold(folder) == _fold(app) or _fold(folder) in gone or is_app_copy(folder):
            return True
    return False


def is_app_copy(folder):
    """True for a folder that holds this app's own scripts (a moved or second copy of the Terminal). Never raises."""
    try:
        return all((Path(folder) / name).is_file() for name in OWN_FILES)
    except (OSError, ValueError):
        return False


def remove(settings, app):
    """A copy of settings without iSaya's hook entries (empty groups and events dropped)."""
    data = copy.deepcopy(settings)
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return data
    gone = gone_copies(data)
    for ev in list(hooks):
        groups = hooks[ev] if isinstance(hooks[ev], list) else []
        kept = []
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                g = {**g, "hooks": [h for h in g["hooks"] if not is_ours(h, app, gone)]}
                if not g["hooks"]:
                    continue
            kept.append(g)
        if kept:
            hooks[ev] = kept
        else:
            del hooks[ev]
    if not hooks:
        del data["hooks"]
    return data


def install(settings, app, python):
    """A copy of settings with exactly one up-to-date set of iSaya hooks."""
    data = remove(settings, app)
    hooks = data.setdefault("hooks", {})
    for ev, groups in wanted(app, python).items():
        hooks.setdefault(ev, []).extend(groups)
    return data


def installed(settings, app):
    """Events that currently run iSaya's hook.py / launch.py."""
    gone = gone_copies(settings)
    return [(ev, h) for ev, h in _entries(settings) if is_ours(h, app, gone)]


def runs(hook, script):
    """True when this entry of ours runs that script (hook.py or launch.py)."""
    words = [str(hook.get("command", "")), *(a for a in hook.get("args") or [] if isinstance(a, str))]
    return any(w.strip().replace("\\", "/").lower().endswith("/" + script) for part in words for w in (part, *part.replace('"', " ").split()))


def read(path):
    """(settings dict, raw text, modified time); a missing file is an empty settings object."""
    path = Path(path)
    if not path.exists():
        return {}, None, None
    text = path.read_text(encoding="utf-8-sig")
    data = json.loads(text)  # a broken settings.json raises here: never overwrite what we cannot read
    if not isinstance(data, dict):
        raise ValueError("settings.json is not a JSON object")
    return data, text, path.stat().st_mtime


class Changed(RuntimeError):
    """settings.json changed while iSaya was working on it: nothing was written."""


def write(path, new, old_text, old_mtime, tries=5):
    """Atomic replace (temp file + os.replace) after a backup of the old text. The change-time check runs right before the
    replace, so a write by Claude meanwhile is never lost (Changed). os.replace is tried a few times: on Windows a reader
    can hold the file open for a moment (PermissionError after the last try). Nothing is left behind on a failure."""
    path = Path(path)
    body = json.dumps(new, indent=2)
    json.loads(body)  # never write something that does not parse
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".isaya-tmp")
    tmp.write_text(body + "\n", encoding="utf-8")
    try:
        if old_mtime is not None and path.stat().st_mtime != old_mtime:
            raise Changed("settings.json changed while iSaya was working on it; nothing written, try again")
        if old_text is not None:
            first = path.with_name(path.name + BACKUP_SUFFIX)
            if not first.exists():  # the settings from before iSaya: never overwritten by a later change
                first.write_text(old_text, encoding="utf-8")
            path.with_name(path.name + LAST_SUFFIX).write_text(old_text, encoding="utf-8")
        for i in range(tries):
            try:
                os.replace(tmp, path)  # atomic: readers see the old or the new file, never half of one
                return
            except PermissionError:
                if i == tries - 1:
                    raise
                time.sleep(0.2)
    finally:
        tmp.unlink(missing_ok=True)
