# 0026: The parts of a repo have their own place in Code

Status: accepted
Date: 2026-12-17
Extends: 0021

## Context
The Code section splits a repo by the project folders that are registered. Someone who has just installed iSaya has none, so a repo
that holds several things, such as iSaya-Suite with three apps and a library, was one long list: every README, decision record and
design file of all of them in the same groups.

## Decision
- A folder inside a repo is a **part** when it has a README of its own, at most three levels down. A repo with at least two parts is
  split: the Tree shows the folders down to each part, and each part has its own groups (Core, Decisions, Design and so on).
- Not a part: a README in or below `docs`, `tests`, `fixtures`, `corpus`, `templates` or `examples`, and a README right in a folder
  that only holds parts (`apps`, `libs`, `packages`, `plugins`, `services`, `tools`). When two parts lie in each other, the upper one counts.
- Only files no project owns are split; a registered project folder keeps its place as before.
- A file's label names the part: "Code · iSaya-Suite / iSaya-md".

## Reasons and alternatives
- A README is what people write for a thing that stands on its own. Manifest files (`package.json`, `pyproject.toml`) were rejected:
  each language has another one, and many parts have none.
- Showing every folder of a repo as on disk was rejected: the groups are what makes a project readable.
- Registering projects at setup was rejected: a new user would have to learn about projects first.

## Consequences
- `dir` of such a file goes down to its part; `root` and `rel` stay the repo's, so reading, saving and links work as before.
- A repo with a single README below its top stays one list.
