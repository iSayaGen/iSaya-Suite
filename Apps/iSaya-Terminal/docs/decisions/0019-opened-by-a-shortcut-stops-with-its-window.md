# 0019: Opened by a shortcut, stops with its window

Status: accepted
Date: 2026-12-16
Amends: 0011 (one consequence: when backups happen)

## Context
Claude Code's SessionStart hook ran `launch.py`, so the dashboard opened by itself with a session and its server then ran until
Windows was shut down. The apps now have Start menu shortcuts and one shared way to start and stop (isaya-core decision 0004).

## Decision
- `isaya.py install` registers `hook.py` only and takes an old `launch.py` entry away. Events are recorded and finished turns are
  copied into the vault whether the dashboard is open or not.
- `launch.py` is what the shortcut runs. A server it started stops a moment after the last window closed, when running work (a
  save, a vault copy, a backup) is finished. `python server.py` by hand keeps running.
- Waiting mod switches are kept in `mods-pending.json`. The next start applies them once no session works; one whose mod was changed
  meanwhile is dropped and the Mods panel says so.
- The copy after each turn registers a new project, because iSaya md reads the registry with the dashboard closed.
- Hooks of a moved Terminal whose old folder is gone are recognised by the entries themselves: our `hook.py` entry, word for word, on
  every event. Never by a folder name.

## Reasons and alternatives
- Keeping the hook beside the shortcut was rejected: two ways to start, and a window nobody asked for.
- Applying waiting switches at once on closing was rejected: a switch made while a session works breaks that session's prompt cache.
- Forgetting them was rejected: a switch must not get lost without a word.

## Consequences
- The daily backup runs only while the dashboard is open; a due one runs about 20 seconds after the next start. The reminder
  still means what it says: it comes after a backup was tried.
- The first page load has to be quick, because every start is a cold one: each folder is looked up on disk once, not once per event.
