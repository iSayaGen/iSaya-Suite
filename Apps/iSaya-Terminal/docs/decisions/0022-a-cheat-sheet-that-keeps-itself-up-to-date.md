# 0022: A cheat sheet that keeps itself up to date

Status: accepted
Date: 2026-12-18

## Context
The Mods panel listed a mod's commands from a file in Claude Code's folder that nobody but its author had. Mods can register commands
while they run, so no file lists them; Claude Code's own list has one line per command and leaves out the variations (`/timer 8h`).
A new user should see every command and variation without any work.

## Decision
- **Where:** one file per harness in the shared data folder, `harness\<harness>\cheatsheet.md` (docs/cheatsheet.md). It is the
  person's own file. isaya-core refuses a data folder inside a git repo, so it is never pushed.
- **Who wins:** the person's own text, then the text of a small model. **One way for every mod,** our own too:
  a `CHEATSHEET.md` in a mod is one more text for the model, not a way of its own.
- **How a missing entry gets written:** the Terminal notices a new or updated mod. After one yes it puts the mod's own texts into
  the installed `/isaya-cheatsheet` skill and leaves a note. The hook that already runs hands the note to the next session that starts (a session reads its skills only then), whose agent starts the
  skill as a separate helper on a small model. The Terminal finds the answer in the helper's transcript, checks it and saves it.
- **The helper has no tool to run, open or fetch anything.** It is a small agent of its own (`~/.claude/agents/isaya-cheatsheet.md`),
  because it reads other people's texts. When a helper opened files, Claude Code also asked the person for permission and their own
  task waited; `allowed-tools` or `disallowed-tools` in the skill makes it ask too. The small agent starts with about 13,000 tokens instead of 41,000.
- **Other people's texts are made harmless** before they go into a skill: no backticks, `$`, `@` or tags, because Claude Code runs or
  fills in some of them before a model reads the skill. Drafts are plain text, and every command must exist in the mod.
- **An uninstalled mod leaves the sheet.** What iSaya wrote goes by itself; when any of it is the person's own text, the Mods panel asks once:
  remove or keep. Only for mods this device had, and never while the harness's list cannot be read.
- **How to uninstall** stands below each table (from the harness, not from a model), and "When to use what" gets one line per mod.
- **A button** does the same in a session of its own: for those who said no, and after two runs without an answer.
- **Harness first:** what is special to one harness lives in `adapters\<harness>\`; the core asks it through the provider.

## Reasons and alternatives
- Reading commands from READMEs by fixed rules: every README is different.
- A template written at install: goes out of date with the next mod.
- A mod that asks a model itself: loads in every session, needs an early-access interface and a second language in this app.
- Taking over a mod's own `CHEATSHEET.md` as it is (free and exact, but a second way beside the model, with a fixed form for authors).
- `claude -p` from the server: many people are signed in only in the desktop app.
- Asking for permission rules at install so the helper may read files: a security setting changed for a small comfort.

## Consequences
- The hook now prints something, once per new mod. It stays silent in sessions that already run and in those a script runs (`claude -p`).
- The session that gets the note waits for the helper in the desktop app, about 15 seconds.
- iSaya writes one file in Claude Code's folder while it runs: its own skill, only after a yes or a press of the button. Every other
  change there still needs a command the person runs.
- The agent may ignore the note. Nothing breaks; the button appears.
