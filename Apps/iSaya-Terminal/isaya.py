"""iSaya Terminal command line: connect iSaya to a harness, disconnect it, or check the setup.

  python isaya.py status              what is connected, where your data lives
  python isaya.py install [--dry-run] [--vault PATH]
                                      make your data folders, add iSaya's hooks to Claude Code's settings.json and
                                      its skills (/note, /isaya-cheatsheet) to ~/.claude, and ask whether to turn the vault on
                                      (while it is off; --vault PATH answers up front) (safe to run again)
  python isaya.py uninstall [--dry-run]  remove them again; your data stays where it is
  python isaya.py vault sweep [--session ID]  copy your sessions into the vault now (also runs by itself)
  python isaya.py vault projects [--merge KEEP OTHER] [--rename ID NAME] [--add-path ID PATH] [--remove-path ID PATH [--yes]]
                                      list the vault's projects (gone folders show "(missing)"), merge or rename them,
                                      add or remove a folder
  python isaya.py vault search "TEXT" [--project NAME] [--since YYYY-MM-DD] [--limit N]
                                      find sessions by what was said (prompts and replies; read-only)
  python isaya.py vault backup [--target PATH]  copy store\\ to a backup folder with robocopy (never deletes there)
  python isaya.py vault forget ID [--yes]  remove one session from the vault for good (without --yes: only show what)

Only Claude Code for now (--harness claude-code). install / uninstall write settings.json atomically,
keep the settings from before iSaya as settings.json.isaya-install-bak (written once) and the previous ones as
settings.json.isaya-install-bak-last, and never touch hooks or settings that are not iSaya's.
The hooks run with a Python that belongs to no other program: the one running install, or, when that is a venv,
the venv's base Python (hook_python). iSaya needs only the standard library, so it has no venv of its own.
"""
import argparse
import json
import os
import sys
from pathlib import Path


def old_python_text(version, executable):
    """Why a Python older than 3.11 is refused, and what to run instead."""
    return (f"iSaya Terminal needs Python 3.11 or newer; this is {'.'.join(map(str, version[:3]))} at {executable}. "
            "Run it with a newer Python, for example: py -3.11 isaya.py install")


if sys.version_info < (3, 11):  # before the core is loaded: an old Python gets this line, not an import error
    sys.exit(old_python_text(sys.version_info, sys.executable))

from isaya_terminal import chromeprofile  # noqa: E402
import core_boot  # noqa: E402
from isaya_terminal import paths  # noqa: E402

if paths.CORE is None:  # run by you in a terminal: ask again out loud, so the full message is shown
    try:
        paths.load_core(quiet=False)
    except core_boot.CoreError as e:
        print(e.message, file=sys.stderr)
        raise SystemExit(1) from None

sys.path.insert(0,str(paths.APP / "adapters" / "claude_code"))
import install as claude  # noqa: E402

SETTINGS = paths.CLAUDE / "settings.json"
PYTHON_EXE = "python.exe" if os.name == "nt" else "python3"


def _same(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def venv_home(venv):
    """The "home" folder in a venv's pyvenv.cfg (where its base Python lives), or None."""
    try:
        text = (Path(venv) / "pyvenv.cfg").read_text(encoding="utf-8-sig")
    except OSError:
        return None
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip().lower() == "home" and value.strip():
            return Path(value.strip())
    return None


def is_venv_python(python):
    """True when this python.exe sits in a venv (a pyvenv.cfg next to it or one folder up)."""
    folder = Path(python).parent
    return (folder / "pyvenv.cfg").is_file() or (folder.parent / "pyvenv.cfg").is_file()


def hook_python(executable=None, prefix=None, base_prefix=None, base_executable=None, version=None):
    """(Path, note) of the Python the hooks will run with, or (None, why it is refused).

    Not in a venv: the Python running this. In any venv (another program's, a project's, uv's temporary one): the
    venv's base Python, so the hooks never depend on a venv that belongs to something else. Paths are kept as they
    are, never resolved (a link such as uv's cpython-3.11-... stays the link). The arguments default to this process."""
    executable = sys.executable if executable is None else executable
    prefix = sys.prefix if prefix is None else prefix
    base_prefix = sys.base_prefix if base_prefix is None else base_prefix
    base_executable = getattr(sys, "_base_executable", None) if base_executable is None else base_executable
    version = sys.version_info if version is None else version
    if tuple(version[:2]) < (3, 11):
        return None, old_python_text(version, executable)
    chosen, note = Path(executable), ""
    if not _same(prefix, base_prefix):  # running in a venv
        base = Path(base_executable) if base_executable else None
        if base is None or _same(base, executable) or not base.is_file():
            home = venv_home(prefix)
            base = home / PYTHON_EXE if home else None
        if base is None:
            return None, (f"this Python runs in the venv {prefix}, and its base Python could not be found "
                          "(no \"home\" in its pyvenv.cfg). Run install with a Python that is not in a venv.")
        chosen, note = base, f"base of the venv {prefix}"
    if not chosen.is_file():
        return None, f"the Python for the hooks does not exist: {chosen}"
    return chosen, note


def chrome_line():
    """The Browser line of install and status."""
    chrome = chromeprofile.find_chrome()
    return f"Chrome: {chrome}" if chrome else chromeprofile.missing_text()


def show_changes(old, new):
    """One line per hook entry removed (-) or added (+), with the Python it runs and the script."""
    def line(h):
        h = json.loads(h)
        return " ".join([str(h.get("command", "")), *h.get("args", [])])
    before = {(ev, json.dumps(h, sort_keys=True)) for ev, h in claude.installed(old, paths.APP)}
    after = {(ev, json.dumps(h, sort_keys=True)) for ev, h in claude.installed(new, paths.APP)}
    for ev, h in sorted(before - after):
        print(f"  - {ev:<20} {line(h)}")
    for ev, h in sorted(after - before):
        print(f"  + {ev:<20} {line(h)}")


LABEL = {"data": "Your data", "cache": "Caches"}


def make_folders(dry):
    """Create the data and cache folders (decision 0006); print only what is not already in place."""
    for what, p, action, note in paths.ensure_folders(dry=dry):
        if action != "exists":
            print(f"{LABEL[what]:<14} {action}: {p}" + (f" ({note})" if note else ""))


# ---------- the vault question (asked, yes suggested: decision 0025) ----------
def ask(prompt):
    """One line from you (the tests replace this)."""
    return input(prompt)


def interactive():
    """True when someone can answer at a terminal (the tests replace this)."""
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except Exception:
        return False


def default_vault():
    """<home>\\Vaults\\iSaya-Vault, where home is the private iSaya folder (isaya-core's keys.home(): $ISAYA_ROOT, else
    "home" in device.json, written by setup), when that place is allowed; else None (then you type a path).
    Never next to the code: the app lives in a repo, and the vault never does."""
    try:
        from isaya_core import keys
        home = keys.home()
    except Exception:  # no core, or a broken device.json: no suggestion, the question still works
        home = None
    if home is None:
        return None
    p = Path(home) / "Vaults" / "iSaya-Vault"
    return None if paths.check_vault(p) else p


def vault_answer(raw):
    """(folder, None) for a usable vault folder, or (None, why it is refused). Expanded like vault_setting reads it."""
    text = raw.strip().strip('"').strip()
    if not text:
        return None, "no folder given"
    p = Path(os.path.normpath(os.path.expandvars(os.path.expanduser(text))))
    if not p.is_absolute():
        return None, "give a full path, such as C:\\Users\\you\\iSaya\\Vaults\\iSaya-Vault"
    why = paths.check_vault(p)
    if why:
        return None, why
    if p.exists():
        if not p.is_dir():
            return None, "that is a file, not a folder"
        if not (p / "store").is_dir() and any(p.iterdir()):
            return None, "that folder already holds other files: pick a new or empty folder, or an existing vault"
    return p, None


def read_local(f):
    """local.json as a dict ({} when missing). Raises ValueError when it cannot be read: it is then never rewritten."""
    try:
        text = f.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise ValueError(f"{f} cannot be read ({e.strerror or e})") from None
    try:
        data = json.loads(text)
    except ValueError:
        raise ValueError(f"{f} is not valid JSON") from None
    if not isinstance(data, dict):
        raise ValueError(f"{f} must hold a JSON object")
    return data


def set_vault(p, settings, f):
    """Add "vault" to local.json (every other key kept, old file kept as .bak), then make the vault's folders. Returns open_vault()'s answer;
    OSError when local.json could not be written. The dashboard's Turn on button uses it too."""
    from isaya_terminal import vaultlib
    vaultlib.write_atomic(f, json.dumps({k: v for k, v in dict(settings, vault=str(p)).items() if k != "vault_was"}, indent=2, ensure_ascii=False) + "\n")
    return paths.open_vault()


def save_vault(p, settings, f):
    try:
        vp, why = set_vault(p, settings, f)
    except OSError as e:
        print(f"Vault          not set: {f} could not be written ({e.strerror or e}); the old file is unchanged.")
        return 1
    if vp is None:
        print(f"Vault          saved as \"vault\" in {f}, but: {why}")
        return 1
    print(f"Vault          on: {vp} (saved as \"vault\" in {f})")
    return 0


def vault_step(dry, given):
    """Ask once per install whether to turn the vault on, while it is off. Returns an exit code."""
    later = 'Turn it on later: in the Settings of iSaya Terminal, or with "python isaya.py install".'
    if os.environ.get("ISAYA_VAULT"):
        vp = paths.vault_setting()
        why = paths.check_vault(vp) if vp else "ISAYA_VAULT is not an absolute path"
        print(f"Vault          set by ISAYA_VAULT: {os.environ['ISAYA_VAULT']}" + (f" (refused: {why})" if why else ""))
        return 0
    f = paths.DATA / "local.json"
    try:
        settings = read_local(f)
    except ValueError as e:
        print(f"Vault          not set up: {e}. Fix it and run install again; it was not changed.")
        return 1
    if settings.get("vault"):
        vp = paths.vault_setting()
        why = paths.check_vault(vp) if vp else "it is not an absolute path"
        print(f"Vault          set in {f}: {settings['vault']}" + (f" (refused: {why})" if why else ""))
        return 0
    if given is not None:
        p, why = vault_answer(given)
        if p is None:
            print(f"Vault          refused: {why}. Nothing written.")
            return 1
        if dry:
            print(f"Vault          would be turned on: {p} (saved as \"vault\" in {f})")
            return 0
        return save_vault(p, settings, f)
    d = default_vault()
    if dry:
        print("Vault          off; install will ask whether to turn it on" + (f" (suggested folder: {d})" if d else ""))
        return 0
    if not interactive():
        print(f"Vault          off (no terminal to ask). {later}")
        return 0
    print("Vault: a private copy of every Claude session on this computer. Claude Code deletes its own after a while (30 days")
    print("  for sessions of the command line). It takes about as much space again as Claude's own history.")
    print('  Search it with: python isaya.py vault search "some words". Nothing is copied while it is off.')
    try:
        if ask("Turn the vault on? [Y/n]: ").strip().lower() not in ("", "y", "yes"):
            print(f"Vault          off. {later}")
            return 0
        for _ in range(3):
            raw = ask(f"Vault folder: press Enter to use {d}, or type another full path: " if d else "Vault folder (a full path): ")
            p, why = vault_answer(raw if raw.strip() or d is None else str(d))
            if p is not None:
                return save_vault(p, settings, f)
            print(f"  Refused: {why}.")
    except (EOFError, KeyboardInterrupt):
        print()
    print(f"Vault          off: nothing written. {later}")
    return 0


def change(action, dry, vault=None):
    python = None
    if action == "install":
        python, note = hook_python()  # first of all: a refusal writes nothing, not even the folders
        if python is None:
            print(f"Stopped, nothing written: {note}")
            return 1
        print(f"Hooks' Python  {python}" + (f" ({note})" if note else ""))
        print(f"Browser        {chrome_line()}")
        make_folders(dry)  # first: the hooks may write before the dashboard opens, and local.json goes there
    old, text, mtime = claude.read(SETTINGS)
    new = claude.install(old, paths.APP, python) if action == "install" else claude.remove(old, paths.APP)
    skills_dir = SETTINGS.parent / "skills"  # next to the settings file, so tests with a temp settings.json stay in temp
    skills = claude.plan_skills(skills_dir, paths.APP, removing=action == "uninstall")
    work = [s for s in skills if s[0] in ("add", "update", "remove")]
    agents_dir = SETTINGS.parent / "agents"
    agents = claude.plan_agents(agents_dir, paths.APP, removing=action == "uninstall")
    agent_work = [a for a in agents if a[0] in ("add", "update", "remove")]
    if new == old and not work and not agent_work:
        print(f"Nothing to do: iSaya is already {'installed' if action == 'install' else 'not installed'} in {SETTINGS.parent}")
    if new != old:
        print(f"{'Would change' if dry else 'Changing'} {SETTINGS}:")
        show_changes(old, new)
    for act, name in skills:
        if act != "same":
            print(f"  {'would ' if dry else ''}{act} skill /{name}" + (" (a skill of yours has this name; left alone)" if act == "skip" else ""))
    for act, name in agents:
        if act != "same":
            print(f"  {'would ' if dry else ''}{act} helper agent {name}" + (" (an agent of yours has this name; left alone)" if act == "skip" else ""))
    if not dry:
        if new != old:
            claude.write(SETTINGS, new, text, mtime)
            print(f"Backup of the previous settings: {SETTINGS.name}{claude.LAST_SUFFIX} (from before iSaya: "
                  f"{SETTINGS.name}{claude.BACKUP_SUFFIX}). New Claude sessions use the new settings.")
        claude.apply_agents(agents_dir, agent_work, paths.APP)  # before the skill that runs in it
        claude.apply_skills(skills_dir, work, paths.APP)
    code = vault_step(dry, vault) if action == "install" else 0  # uninstall never touches the vault or local.json
    if dry:
        print("Dry run: nothing written.")
    return code


def status():
    try:
        settings = claude.read(SETTINGS)[0]
    except Exception as e:
        settings = {}
        print(f"Claude settings could not be read: {e}")
    hooks = claude.installed(settings, paths.APP)
    old_start = [h for _, h in hooks if claude.runs(h, "launch.py")]
    events = sorted({ev for ev, h in hooks if claude.runs(h, "hook.py")})
    stale = [h for _, h in hooks if Path(str((h.get("args") or [""])[0])).parent != paths.APP]
    ok = sys.version_info >= (3, 11)
    print(f"App folder     {paths.APP}")
    for what, folder in (("data", paths.DATA), ("cache", paths.CACHE)):
        unset = "APPDATA" if what == "data" else "LOCALAPPDATA"
        print(f"{LABEL[what]:<14} {folder or f'(unknown: {unset} is not set)'}")
    vp = paths.vault_setting()  # only checked here, never created
    why = paths.check_vault(vp) if vp else paths.VAULT_UNSET
    print(f"Vault          {vp}" if not why else f"Vault          off: {why}")
    print(f"Claude Code    {SETTINGS} " + ("(found)" if SETTINGS.exists() else "(not found)"))
    print(f"Hooks          {len(events)}/{len(claude.EVENTS)} events" + (f": {', '.join(events)}" if events else " (run: python isaya.py install)"))
    if stale:
        print(f"               {len(stale)} entries point at another folder; run install to fix them")
    if old_start:
        print("               an older version still opens the dashboard at session start (launch.py); run install to remove that")
    for py in sorted({str(h.get("command", "")) for _, h in hooks}):
        why = "not found" if not Path(py).is_file() else "in a venv: run install again to use its base Python" if is_venv_python(py) else ""
        print(f"Hooks' Python  {py}" + (f" ({why})" if why else ""))
    sk = claude.plan_skills(SETTINGS.parent / "skills", paths.APP) + claude.plan_agents(SETTINGS.parent / "agents", paths.APP)
    print(f"Skills         {sum(a == 'same' for a, _ in sk)}/{len(sk)} up to date" + ("" if all(a == "same" for a, _ in sk) else " (run: python isaya.py install)"))
    print(f"Python         {sys.version.split()[0]} " + ("OK" if ok else "(needs 3.11 or newer)"))
    print(f"Browser        {chrome_line()}")
    return 0


def vault_sweep(a):
    """Copy the harness's sessions into the vault now (the hook runs this with --session and --quiet)."""
    vault, why = paths.open_vault()
    if vault is None:
        if not a.quiet:
            print(why)
        return 1
    from isaya_terminal import providers  # the same provider the server uses
    prov = providers.load(str)
    if "vault" not in prov.capabilities:
        if not a.quiet:
            print(f"The {prov.name} harness cannot be copied into a vault.")
        return 1
    rep = prov.sweep_vault(vault, a.session)
    if rep is None:
        return 1
    if a.session:
        register_project(vault, prov.name, a.session)
    if not a.quiet:
        if rep.get("locked"):
            print("Another copy is running right now; nothing to do.")
        else:
            print(f"Vault {vault}: seen {rep['seen']}, copied {rep['copied']}, skipped {rep['skipped']}, versioned {rep['versioned']}, "
                  f"gone {rep['gone']}, back {rep['back']}, memory snapshots {rep['memory_snapshots']}, {rep['seconds']} s")
        for e in rep["errors"]:
            print(f"  error: {e}")
    return 1 if rep["errors"] else 0


def register_project(vault, harness, sid):
    """A session in a folder that is no project yet: register it now, as the dashboard does while it is open, so iSaya md sees a
    new project with the dashboard closed too. The decision is the server's own (server.session_groups); it is asked only for a
    folder nobody knows, which is rare: it reads the whole event log. Never raises (the copy itself is done)."""
    from isaya_terminal import grouping
    from isaya_terminal.projects_registry import Registry, open_home
    try:
        meta = grouping.read_meta(os.path.join(os.fspath(vault), "store", "meta", "sessions", harness, f"{sid}.harness.json"))
        reg = Registry(open_home(vault))
        own = reg.base_path((meta or {}).get("cwd"))
        if own is None or reg.data() is None or reg.find(own) is not None:
            return False
        import server  # its readers of the log, the vault and the harness (an import starts nothing)
        server.session_groups()
        return True
    except Exception:
        return False


def sessions_inside(vault, reg, folder):
    """How many sessions grouping counts in folder or below it. Every source grouping uses, through its own lookup
    (grouping.session_cwds): the event log with its archive (latest cwd, session_cwd remap included), the vault's
    harness.json (minus forgotten sessions) and the harness's own transcripts."""
    from isaya_terminal import grouping
    import server  # the server's readers of the log, the vault and the harness (an import starts nothing)
    from isaya_terminal.projects_registry import _norm
    r = _norm(folder)
    events = {sid: (row["cwd"], row["harness"]) for sid, row in (server.all_sessions(wait=True) or {}).items()}
    index = grouping.session_cwds(events, server.vault_metas(vault) if vault else {}, server.folder_hints(reg))
    cwds = [c for c, _ in index.values()]
    return sum(1 for c in cwds if isinstance(c, str) and c.strip()
               and (_norm(c) == r or _norm(c).startswith(r + "\\") or _norm(c).startswith(r + "/")))


def vault_projects(a):
    """List the projects (projects.json in the shared data folder) and merge suggestions (a folder that is gone shows "(missing)"),
    or merge / rename them / add or remove a folder."""
    from isaya_terminal import projects_registry
    vault = paths.open_vault()[0] if paths.vault_setting() else None
    try:
        reg = projects_registry.Registry(projects_registry.open_home(vault, paths.vault_setting()))
    except Exception as e:  # no data folder, or an old list that cannot be read: the sentence says which
        print(f"Stopped: {e}")
        return 1
    if a.merge:
        reg.merge(*a.merge)
        print(f"Merged {a.merge[1]} into {a.merge[0]}.")
    if a.rename:
        reg.rename(*a.rename)
        print(f"Renamed {a.rename[0]} to {a.rename[1].strip()}.")
    if a.add_path:
        reg.add_path(*a.add_path)
        print(f"Added {a.add_path[1].strip()} to {a.add_path[0]}.")
    if a.remove_path:
        pid = a.remove_path[0]
        stored = reg.stored_path(*a.remove_path)  # checks id, path and last folder before anything is said about sessions
        n = sessions_inside(vault, reg, stored)
        if n and not a.yes:
            print(f"Not removed: {n} session{'' if n == 1 else 's'} ran inside {stored}. Without this folder "
                  f"they would register a new project of their own. Run again with --yes to remove it anyway.")
            return 1
        reg.remove_path(*a.remove_path)
        print(f"Removed {stored} from {pid}." + (f" ({n} session{'' if n == 1 else 's'} ran there.)" if n else ""))
    if a.merge or a.rename or a.add_path or a.remove_path:
        return 0
    data = reg.data()
    if data is None:
        print(f"Stopped: {reg.error}")
        return 1
    projects = data["projects"]
    if not projects:
        print(f"No projects yet in {reg.file}. They appear when iSaya Terminal is open.")
    for pid, p in sorted(projects.items()):
        print(f"{pid}  {p['name']}" + (f"  (git {p['git_root_commit'][:10]})" if p.get("git_root_commit") else ""))
        for path in p["paths"]:
            print(f"    {path}" + ("" if os.path.isdir(path) else "  (missing)"))
    sug = reg.suggestions()
    if sug:
        print("Maybe one project (same first git commit); merge with --merge KEEP OTHER:")
        for ids in sug:
            print("  " + ", ".join(ids))
    return 0


def _provider():
    from isaya_terminal import grouping
    from isaya_terminal import providers  # the same provider the server uses
    return providers.load(grouping.project_name)


def _reg_hints(vault, prov):
    """The registry + what the harness's folders add to the grouping (the same inputs the server uses)."""
    from isaya_terminal import grouping
    from isaya_terminal import projects_registry
    try:
        reg = projects_registry.Registry(projects_registry.open_home(vault), grouping.project_name)
    except Exception:
        reg = None  # the folder names decide
    folders = prov.folders() if "projects" in prov.capabilities else []
    return reg, grouping.harness_hints(folders, reg, prov.folder_key, prov.name)


def _vault_readonly():
    """(vault folder, "") or (None, why): checked like `status`, never created (search must not write)."""
    vp = paths.vault_setting()
    why = paths.check_vault(vp) if vp else paths.VAULT_UNSET
    if why:
        return None, "Vault off: " + why
    if not (vp / "store" / "raw").is_dir():
        return None, f"Vault {vp} has no store\\raw\\ yet: nothing to search (the first sweep makes it)."
    return vp, ""


def vault_search(a):
    """Search the raw copies for TEXT: compact output (at most --limit sessions, one snippet each, a summary line)."""
    try:
        sys.stdout.reconfigure(errors="replace")  # an old console code page must not crash on "…" or emoji
    except (AttributeError, ValueError):
        pass
    vault, why = _vault_readonly()
    if vault is None:
        print(why)
        return 1
    from isaya_terminal import vault_search as vs
    prov = _provider()
    if "vault" not in prov.capabilities:
        print(f"The {prov.name} harness has no vault transcripts to search.")
        return 1
    reg, hints = _reg_hints(vault, prov)
    try:
        rep = vs.search(vault, a.id, vs.parsers(prov), a.project, a.since, a.limit, reg, hints)
    except ValueError as e:
        print(f"Stopped: {e}")
        return 1
    for h in rep["hits"]:
        print(f"{h['date']}  {h['project']}  \"{h['title'][:60]}\"  {h['id'][:8]}"
              + (f"  ({h['turns']} matching turns)" if h["turns"] > 1 else ""))
        print(f"    {'you' if h['role'] == 'user' else 'AI'}: {h['snippet']}")
    n, shown = rep["sessions"], len(rep["hits"])
    scope = "".join([f" in project {a.project}" if a.project else "", f" since {a.since}" if a.since else ""])
    if not n:
        print(f"No matches for \"{' '.join(a.id.split())}\"{scope} ({rep['searched']} sessions searched).")
    else:
        print(f"{rep['turns']} matching turn{'' if rep['turns'] == 1 else 's'} in {n} session{'' if n == 1 else 's'}{scope}"
              + (f"; showing the newest {shown} (--limit N for more)." if shown < n else "."))
    for e in rep["errors"][:3]:
        print(f"  skipped: {e}")
    return 0


def vault_backup(a):
    """Copy store\\ to the backup target with robocopy (adds and updates only; never deletes in the target)."""
    vault, why = paths.open_vault()
    if vault is None:
        print(why)
        return 1
    from isaya_terminal import vault_backup as vb
    code, lines = vb.backup(vault, a.target)
    for line in lines:
        print(line)
    return code


def vault_forget(a):
    """Remove one session from the vault for good: a dry run unless --yes."""
    from isaya_terminal import grouping
    if not a.id or not grouping.SAFE_ID.fullmatch(a.id):
        print("Refused: a session id has 1-128 letters, digits, - or _. Nothing removed.")
        return 1
    vault, why = paths.open_vault()
    if vault is None:
        print(why)
        return 1
    from isaya_terminal import vault_forget as vf
    sid, harness = a.id, a.harness
    if not a.yes or a.dry_run:
        plan = vf.forget_plan(vault, harness, sid)
        print(f"Would forget {harness} session {sid}:")
        for rel, n in plan["store"]:
            print(f"  {rel}" + (f"  ({n} file{'' if n == 1 else 's'})" if rel.endswith(("\\", "/")) else ""))
        if not plan["store"]:
            print("  (nothing of it is stored in the vault)")
        print("  + a tombstone in store\\meta\\tombstones.json, so it is never copied again")
        for e in plan["errors"]:
            print(f"  error: {e}")
        if plan["in_harness"]:
            print("The harness still has this session in its own folder; iSaya never deletes it there.")
        print("Dry run: nothing removed. Run again with --yes to forget it.")
        return 1 if plan["errors"] else 0
    rep = vf.forget(vault, harness, sid)
    if not rep["locked"] and (rep["tombstone"] or rep["removed"] or not rep["errors"]):
        from isaya_terminal import groups_store, projects_registry
        try:
            if groups_store.drop(projects_registry.open_home(vault), harness, sid):
                rep["removed"].append("the group you picked for it")
        except Exception as e:
            rep["errors"].append(f"the group you picked for it: {e}")
    if rep["locked"]:
        print("A vault sweep is running right now; try again in a minute. Nothing removed.")
        return 1
    if rep["errors"] and not (rep["tombstone"] or rep["removed"]):
        for e in rep["errors"]:
            print(f"Stopped: {e}")
        return 1
    print(f"Forgot {harness} session {sid}: " + ("tombstone added" if rep["tombstone"] else "tombstone was already there")
          + f", {len(rep['removed'])} store item{'' if len(rep['removed']) == 1 else 's'} removed.")
    for rel in rep["removed"]:
        print(f"  removed {rel}")
    for e in rep["errors"]:
        print(f"  error: {e}")
    return 1 if rep["errors"] else 0


VAULT_COMMANDS = {"sweep": vault_sweep, "projects": vault_projects, "search": vault_search, "backup": vault_backup,
                  "forget": vault_forget}
TAKES_ARG = {"forget": "SESSION_ID", "search": '"TEXT"'}  # the only commands with a positional argument


def main(argv=None):
    ap = argparse.ArgumentParser(prog="isaya", description="Connect iSaya Terminal to a harness.")
    ap.add_argument("action", choices=["status", "install", "uninstall", "vault"])
    ap.add_argument("cmd", nargs="?", choices=sorted(VAULT_COMMANDS), help="with vault: sweep (copy all sessions into the vault), "
                    "projects (list, merge, rename, add or remove a folder), search TEXT (find sessions), backup (robocopy store), forget ID (remove a session)")
    ap.add_argument("id", nargs="?", metavar="ID_OR_TEXT", help="vault forget: the session id; vault search: the text")
    ap.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    ap.add_argument("--harness", default="claude-code", choices=["claude-code"])
    ap.add_argument("--session", help="vault sweep: copy only this session id")
    ap.add_argument("--quiet", action="store_true", help="vault: print nothing (used by the hook)")
    ap.add_argument("--merge", nargs=2, metavar=("KEEP", "OTHER"), help="vault projects: move OTHER's folders into KEEP")
    ap.add_argument("--rename", nargs=2, metavar=("ID", "NAME"), help="vault projects: give a project another name")
    ap.add_argument("--add-path", nargs=2, metavar=("ID", "PATH"), help="vault projects: one more folder for a project")
    ap.add_argument("--remove-path", nargs=2, metavar=("ID", "PATH"),
                    help="vault projects: take a folder away from a project (never its last one)")
    ap.add_argument("--vault", metavar="PATH", help="install: turn the vault on in this folder without asking")
    ap.add_argument("--target", help="vault backup: the backup folder (remembered for next time)")
    ap.add_argument("--yes", action="store_true", help="vault forget: really remove (without it: only show what would go); "
                    "vault projects --remove-path: remove even when stored sessions ran in that folder")
    ap.add_argument("--project", help="vault search: only sessions of this project")
    ap.add_argument("--since", metavar="YYYY-MM-DD", help="vault search: only turns from this day on")
    ap.add_argument("--limit", type=int, default=10, help="vault search: at most this many sessions (default 10)")
    a = ap.parse_args(argv)
    if (a.action == "vault") != (a.cmd is not None):
        ap.error("usage: isaya.py vault " + "|".join(sorted(VAULT_COMMANDS)))
    if (a.cmd in TAKES_ARG) != (a.id is not None):
        ap.error(f"usage: isaya.py vault {a.cmd} {TAKES_ARG[a.cmd]}" if a.cmd in TAKES_ARG
                 else "usage: only vault forget SESSION_ID and vault search \"TEXT\" take an argument")
    if a.limit < 1:
        ap.error("--limit must be 1 or more")
    if a.vault is not None and a.action != "install":
        ap.error("--vault goes with install only")
    try:
        if a.action == "vault":
            return VAULT_COMMANDS[a.cmd](a)
        return status() if a.action == "status" else change(a.action, a.dry_run, a.vault)
    except (ValueError, RuntimeError, OSError) as e:
        print(f"Stopped, nothing written: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
