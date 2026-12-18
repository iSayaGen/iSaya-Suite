# 0001: Raw copies are the truth; Obsidian opens only the generated library

Status: accepted
Date: 2026-10-29

## Context
The vault keeps every AI session's history, whatever harness made it, and should be readable in Obsidian. Harnesses use different transcript formats, and a shared cross-harness schema would have to be designed before a second harness is even in daily use. Obsidian indexes every file in the folder it opens, which is slow and noisy for raw JSONL and metadata.

## Decision
Raw harness files are copied as-is into `store\`, tagged with harness and original session id. Everything else is derived from them and can be rebuilt. Obsidian opens `library\` only; `store\` (raw + meta) stays outside it.

## Reasons and alternatives
- Verbatim copies keep the vault harness-independent: a new harness only needs a copier adapter, not a new schema.
- A shared transcript schema was rejected for now: costly to design, and wrong guesses would lose data.
- Ignore filters inside one Obsidian vault were rejected: fragile, and one wrong setting exposes raw data to plugins.

## Consequences
- Generated notes can be deleted and re-rendered at any time without loss.
- Two folders to understand (`store\` vs `library\`), documented in the vault's README.
- The vault is never in git, a sync folder or the app folder.
