# 0005: Grouping order and project identity

Status: accepted (where the two files lie: changed by 0023)
Date: 2026-10-29

## Context
Sessions should be grouped the way the user filed them. Groups can come from several places: the user's own choice in iSaya, the harness's sidebar groups, and the folder the session ran in. One project can span several folders (a workspace and a code repo, renamed or moved folders, worktrees).

## Decision
- Grouping order: user override (`user.json`) → harness group (read-only, fail-soft) → project registry → `General`. The UI shows which source decided the group.
- Project identity: the user's mapping in `projects.json` is primary. A shared git root commit is only a suggestion to merge paths. Worktrees map to their parent. Folders named `Workspaces` or `scratch` are never a project (added 2026-11-02).

## Reasons and alternatives
- The user's explicit choice always wins; automatic sources only fill gaps.
- Identity by git root commit alone was rejected: forks and copied repos share it, and folders without git have none.
- Reading harness groups fails soft, so a harness format change never breaks grouping.

## Consequences
- Merging or renaming projects is a user action (`isaya.py vault projects --merge / --rename`).
- Sessions started in a parent folder by mistake need a manual fix in the registry.
