# 0004: Deleted sessions are kept until an explicit Forget

Status: accepted
Date: 2026-10-29

## Context
Users delete sessions in the harness, sometimes by mistake, and harnesses clean up old sessions on their own. The vault exists to keep history safe, but users must also be able to remove something for good.

## Decision
A session that disappears from the harness stays in the vault, marked `gone_from_harness: <date>` and shown as such in the UI. It is removed only by an explicit Forget (`isaya.py vault forget <id>`, with `--dry-run`), which deletes raw copy, meta, notes and backups, and adds a tombstone so the copier never re-imports it.

## Reasons and alternatives
- Following the harness's deletions was rejected: that is exactly the loss the vault protects against.
- Forget is a CLI command, not a button, so it is never triggered by a stray click.

## Consequences
- The vault only grows unless the user forgets sessions.
- Tombstones must be checked on every sweep.
