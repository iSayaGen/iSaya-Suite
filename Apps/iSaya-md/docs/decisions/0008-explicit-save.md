# 0008: Explicit save

Status: accepted
Date: 2026-11-05

## Context
A person may edit a file and not want that change on disk yet. Agents and git work on the same files at the same time.

## Decision
- Saving is explicit: a Save button in the Page header, and Ctrl+S.
- There is no autosave.
- A save is conditional on the version that was read. If the file has changed on disk, the save shows "Changed on disk" instead of overwriting it.

## Reasons and alternatives
Reason: the file on disk changes only when the person says so.

Alternative considered: autosave after a pause. It loses no work, but half-done edits reach agents and git.

## Consequences
- The Page shows an unsaved marker.
- The app warns before unsaved work can be lost.
