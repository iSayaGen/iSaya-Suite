# 0006: Backup copies the store and never deletes

Status: accepted
Date: 2026-10-29

## Context
The vault's `store\` is the only copy of history the user owns once a harness deletes its files. `library\notes\` and `library\_edited\` hold the user's own writing, which exists nowhere else. A backup that mirrors deletions would spread a mistake to the backup.

## Decision
`isaya.py vault backup` runs `robocopy <vault>\store <target> /E` (plus `library\notes\` and `library\_edited\`), never `/MIR` or `/PURGE`, to a target the user picks, preferably an encrypted external drive. Lock and temp files are skipped. The Disk window shows "last backup N days ago".

## Reasons and alternatives
- Robocopy ships with Windows: no extra package, fast incremental copies.
- Mirroring was rejected: a deletion or corruption in the vault would reach the backup on the next run.
- Generated notes are not backed up: they can be rebuilt from the store (0001).

## Consequences
- The backup only grows; cleaning it is a manual step.
- Backup runs when the user starts it; the Disk window reminds when it is old.
