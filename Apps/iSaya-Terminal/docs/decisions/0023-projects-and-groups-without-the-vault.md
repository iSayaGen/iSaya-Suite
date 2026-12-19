# 0023: Projects and picked groups without the vault

Status: accepted
Date: 2026-12-19
Changes: 0005 (where `projects.json` and the picked groups lie)

## Context
The project list and the groups a person picks lay in the vault. The vault is off by default, so a new user of iSaya md saw only the
Code folder, and could not file a session under another group.

## Decision
- `projects.json` lies in the shared data folder. Every folder a person worked in with an agent becomes a project, vault or not.
- The picked groups lie in `harness\<harness>\groups.json` there, one file per harness.
- What an older version kept in the vault is copied once, while the data folder has no list yet. The vault's files stay as they are.
- The vault holds copies of sessions and nothing else a person set.

## Reasons and alternatives
- Turning the vault on for everyone: it copies every session, which a person should choose.
- Both places, vault first: two lists that drift apart.

## Consequences
- iSaya md needs neither the vault nor the Terminal's folder to list projects; the Terminal fills the list while it is open.
- The vault's daily backup no longer covers the list. It fills itself again; only renames, merges and picked groups would be lost.
- Paths are stored as they are on each computer. On another computer with other folders, the same project registers once more.
