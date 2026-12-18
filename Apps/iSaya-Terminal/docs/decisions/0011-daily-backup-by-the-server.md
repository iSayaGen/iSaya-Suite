# 0011: The server backs up the store once a day by itself

Status: accepted
Date: 2026-11-11
Supersedes: the "Backup runs when the user starts it" consequence of 0006. Everything else in 0006 stands
(robocopy, adds and updates only, never `/MIR` or `/PURGE`, lock and temp files skipped).

## Context
The backup ran only when started by hand, and a reminder appeared only after 14 days. In practice a week went by without
a backup. The store is the only lasting copy of sessions a harness has deleted, so a week of history was unprotected.

## Decision
- In its 10-minute vault round, after the sweep, the server runs `vault_backup.backup` when `vault_backup.due` says so:
  a target is remembered in `backup.json`, the last good backup is older than 24 hours (or there is none yet), and no
  attempt ran in the last 6 hours.
- The server never picks a target. The first backup, with `--target`, stays a command the user runs.
- A failed run goes to the health list once per attempt; the next try is 6 hours later, so an unplugged drive is not
  hit every round. An unreadable `backup.json` stops the automatic run (the command line says why).
- The reminder now appears when the last good backup is more than 3 days old: with daily runs that means it keeps failing.
- `isaya.py vault backup` still runs a backup at once, as before.

## Reasons and alternatives
- A Windows scheduled task was rejected: it is configuration outside the app that install and uninstall would have to
  manage, and it would run while the vault is being swept unless it took the same lock anyway.
- Backing up after every sweep was rejected: robocopy is incremental, but checking every file every 10 minutes is wasted work.
- Only lowering the reminder threshold was rejected: a reminder still needs a person to act.

## Consequences
- Backups happen only while the dashboard server runs; with the server off for days, the reminder covers it.
- A backup briefly holds the copier lock, so a sweep started by a hook in that moment reports "locked" and the next round
  catches up.
