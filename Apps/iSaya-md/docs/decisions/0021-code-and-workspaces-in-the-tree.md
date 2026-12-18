# 0021: Code and Workspaces in the Tree

Status: accepted
Date: 2026-12-10

## Context
The repos now live side by side in one Code folder, often inside a suite folder (`Code\<suite>\<repo>`), and one repo can hold
the code of several projects (a monorepo with `Apps\` and `Libs\`). The workspaces live elsewhere. The Tree's Projects section
mixed both places per project, so it could not show what a repo really holds, or code that no project owns (a repo's own README).

## Decision
- isaya-core keeps the Code folder per device: `code_root` in `device.json` (`settings.code_root()`, API 1.2), written by setup
  (`--code`, else the folder above the iSaya-Suite repo). It is never guessed from where the core or an app lives.
- The server walks the Code folder as its own source (`code`), with its own file limit: every git repo up to three levels down
  (not looked into below its `.git`) and each folder right inside the Code folder that holds no repo. The Code folder itself is
  never a root, so the walk rules stay as they are. A registered project folder inside it keeps its files (a file is listed once).
- A row keeps `source` and `project` and gets `section` (`code` or `workspaces`; none for Workbench and Library) and `dir`
  (the folder names from the Code folder down to its root). `ignored: true` marks a Code file git ignores
  (`git check-ignore --stdin`, one call per repo, kept until that repo's files change; no git means not marked).
- The Tree's Projects section becomes two: **Code** mirrors the Code folder (folders down to repos and project folders, then the
  usual groups) and **Workspaces** lists the workspaces (a code folder outside the Code folder stays next to its workspace). A folder
  lights everything below it, only inside its section. Ignored files are dimmed and marked. A project's code folder and its
  workspace link to each other (`→ workspace`, `→ code`). Chips: All, Code, Workspaces, Workbench, Library. Fold keys change once.
- Cascade lists the sections in its first column; Lanes keep one lane per project, plus a Code lane for files no project owns;
  Table gets a Section column.
- Map: one cluster per project as before, plus a Code cluster for files no project owns. A lit folder lights its files in every
  cluster, with a faint outline around each cluster that holds lit files.
- Pick up: the Backlog cards of projects whose code shares a repo sit under a heading named after that repo (it folds and is
  remembered; cards inside go newest change first). Hand to harness: the owning project decides as before; a Code file no project
  owns goes to the cross-project workspace.
- With no Code folder set there is no Code section; the Workspaces section says how to set one.

## Reasons and alternatives
- Mirroring the disk instead of the project list shows unregistered repos and what a public repo really holds.
- Walking the Code folder itself was rejected: it may sit right inside the user folder, which the walk rules refuse on purpose.
- Hiding ignored files was rejected: they are often the private notes a person needs; a mark is enough.

## Consequences
- Every repo in the Code folder is listed, and its Markdown files can be opened and saved from this app, as with any listed root.
- One git process per repo after a file is added or removed in it; a changed `.gitignore` alone shows after the next such change.
- Fold states of the Tree reset once.
