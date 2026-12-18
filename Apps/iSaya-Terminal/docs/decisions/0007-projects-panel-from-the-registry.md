# 0007: The Projects panel comes from the project registry

Status: accepted
Date: 2026-11-03

## Context
The Projects panel and the project points on the designs listed one entry per raw harness folder (Claude Code makes one per
working folder). Session grouping already used the project registry (0005). The two disagreed: every scratch folder became an
entry, a folder of workspaces became a "project", and a project that moved showed up once per old location. Claude Code
names its folders after the working folder with every non-alphanumeric character replaced, so a folder name cannot be
turned back into a path reliably (two paths can share a name, long names are shortened with a hash).

## Decision
- The panel is rolled up from the same decision as the session groups (`grouping.compute`), so both always agree. A session
  counts once, under its project; sessions without a project add up in one "Scratch" row that has no point in the designs.
- The provider only returns raw folder rows and its folder-naming rule (`folders()`, `folder_key()`); naming projects is the core's job.
- Extends 0005: when a session's own folder has no project (scratch, temp, a folder of workspaces, home), it counts under the
  project of the harness folder it is stored in, matched by name, and only when exactly one project has that name.
- The panel is read-only: it never registers a project. New folders register through the session groups and the CLI as before.
- A project's folders are edited with `isaya.py vault projects --add-path / --merge / --rename`.

## Reasons and alternatives
- A second rule only for the panel was rejected: two copies of one rule is what made the views disagree.
- Matching folders by name first was rejected: the name is lossy. A session's own working folder decides; the name is only a
  fallback for sessions that started in a scratch folder and for folders that hold memories but no sessions.
- Registering projects while drawing the panel was rejected: a read-only view must not write the registry or call git.

## Consequences
- The panel, the session groups and the library notes show the same project for every session.
- A session started in scratch and later moved into a project folder now groups under that project in all three.
- "All files" walks every folder of a project, but never inside or around the harness's folders or iSaya's own data, never
  inside the vault or temp, and never a folder directly inside the home folder. A project that lives directly in home loses "All files".
- A harness without folder rows still gets its projects from the event log, through the same roll-up.
