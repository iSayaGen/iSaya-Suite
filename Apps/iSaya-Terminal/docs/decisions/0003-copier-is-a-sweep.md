# 0003: The copier is a repeatable sweep that never shrinks a copy

Status: accepted
Date: 2026-10-29

## Context
Harnesses write transcripts continuously and may delete or rewrite them later. Hooks can be missed (app closed, hook timeout, harness update), and some transcripts live in nested folders (subagents) or long paths.

## Decision
The copier is a sweep, not a hook-only action: it walks every `*.jsonl` recursively, uses long-path syntax, and copies by size + mtime. It never replaces a copy with a smaller one or one whose start differs; the old copy is kept as `<id>.<timestamp>.jsonl`. Hooks and app start only trigger a sweep.

## Reasons and alternatives
- A sweep catches up on anything a missed hook skipped, and running it twice is harmless.
- Hook-only copying was rejected: one missed event means lost history.
- Mirroring the harness folder was rejected: a harness that truncates or deletes a file would take the vault copy with it.

## Consequences
- Some duplicate old copies on disk when a harness rewrites a transcript.
- A run log (`copier-log.jsonl`) is needed to see what each sweep did.
