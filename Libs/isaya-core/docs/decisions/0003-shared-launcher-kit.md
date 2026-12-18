# 0003: The launcher helpers live in the core

Status: accepted
Date: 2026-12-10
Extends: 0001

## Context
iSaya-db's `isaya_db/launcher.py` and iSaya-md's `isaya_md/launcher.py` held the same helpers: a connection and a request to
the app's own server, `probe`, `alive`, `settle`, `pythonw`, `start_server`, `wait_for_server`, `find_browser`, `profile_folder`,
`work_area`, and the constants for timings, the browser and detached starts. A test in iSaya-db compared the two files' syntax
trees so they could not drift, but every fix still had to be made twice.

The helpers read each app's own names: the app name in messages and in the profile folder, what its `/ping` answers, its host
and its folder (for `run.py serve`). So sharing them needs a small API, not a plain move.

iSaya-db's `run.py` used to open the window even without a usable core (quiet mode), so the page could show why. iSaya-md stops
with one line instead, which the starter (the Terminal's health list) shows.

## Options
- **A. A module in the package.** Apps import it like any other part of the core.
- **B. A master file copied byte for byte into each app**, like the bootstrap.
- **C. Keep the two copies** and the syntax-tree test.

## Decision
A. `isaya_core.launchkit`, API 1.3:
- `Kit(app, ping_name, repo, host)`: `connection`, `ask`, `probe`, `alive`, `settle`, `start_server`, `wait_for_server`,
  `profile_folder`. The timings are attributes of the kit (`alive_seconds`, `grace_seconds`, `closed_seconds`,
  `start_seconds`, `timeout`), so an app's tests patch its kit, never module names.
- Module level: `Stop`, `OTHER`, `BROWSERS`, `PLACES`, `QUIET`, `DETACHED`, `pythonw()`, `find_browser(env)`, `work_area()`.
- What differs stays in each app's `launcher.py`: window size and place, `open_window`, `hand_over`, `launch`, iSaya-db's
  replacing of a server that runs older code and its path gate.
- The name is not `launch.py`: a folder with `launch.py` is how the iSaya Terminal's folder is recognised.

## Reasons and alternatives
- A is what the ecosystem decided for shared code: one shared kit every app depends on, no copies (ecosystem decisions 0001,
  0005 point 8, 0009 point 5). Something moves in when a second app needs it; this is the second app.
- B was rejected: the ecosystem rules out copying the core's files into apps (ecosystem decision 0005, alternatives), and the
  bootstrap is the one deliberate copy (ecosystem decision 0009 point 7), because it must run before the core is found. The
  window does not have to.
- C was rejected: copies go stale (ecosystem decision 0001), and a test that compares them only finds the drift after the fact.

## Consequences
- Each app's launcher needs the core. iSaya-db now does what iSaya-md does: without a usable core, a detached window start
  prints one line and stops (iSaya-db decision 0006). `run.py serve` still runs without the core there, and its page says why.
- Both apps need API 1.3 and list `launchkit` among the modules they load at start, so a core without it fails at once with
  the usual message.
- iSaya-db's `tests/test_launcher_in_step.py` is gone. The helpers are tested once, in `tests/test_launchkit.py`; each app's
  tests keep its launch flow.
- A new app builds a `Kit` instead of copying another app's launcher.
